(* Host SPI target: turns SPI frames into word reads and writes on a simple
   register bus (docs/host-interface.md sections 1 and 2).

   SPI mode 0, MSB first. SCK, MOSI and CS_N pass through 2-flop
   synchronizers on the 60 MHz clock. MOSI is sampled on a synchronized SCK
   rising edge; MISO changes on a synchronized falling edge, from a register,
   so it lags the pad's falling edge by 3 to 4 clocks.

   Frames:
     WRITE: 0x01, ADDR (16), then 32-bit words. Each complete word pulses [wr]
            with [addr] and [wdata].
     READ:  0x02, ADDR (16), a turnaround byte, then 32-bit words on MISO.
            [rd] pulses with [addr] after the address (first word) and after
            bit 24 of each word (the next word). The register bus answers
            with [rvalid] and [rdata] some clocks later, before the word is
            due on MISO. [consume] pulses on the SCK rising edge where the
            host samples a read word's first bit: from then on the word
            counts as read. In mode 0, SCK falls once more after a frame's
            last bit and MISO shows the next word's first bit, but no rising
            edge follows, so that word is not consumed. A FIFO read pops
            on [consume] (B-01).
   After each word the address increments, except for the engine FIFO ports
   ([fifo_port]). Unknown commands ignore the rest of the frame. Raising
   CS_N ends a frame and drops a partial word. *)

open! Core
open! Hardcaml
open! Signal

let cmd_write = 0x01
let cmd_read = 0x02

(* Engine block FIFO ports, offsets 0x20 (TX_FIFO) and 0x21 (RX_FIFO) inside
   0x1000 + 0x40 e: a burst stays on one address. *)
let fifo_port addr =
  select addr 15 8 ==:. 0x10 &: (select addr 5 1 ==:. 0x10)
;;

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; sck : 'a
    ; mosi : 'a
    ; cs_n : 'a
    ; rvalid : 'a
    ; rdata : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { wr : 'a
    ; rd : 'a
    ; addr : 'a [@bits 16]
    ; wdata : 'a [@bits 32]
    ; miso : 'a
    ; active : 'a
    ; consume : 'a
    }
  [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~reset:i.clear () in
  let sync d = reg spec (reg spec d) in
  let sck = sync i.sck in
  let mosi = sync i.mosi in
  (* CS_N resets to 1 (deselected) so a frame never starts out of reset. *)
  let cs_spec = Reg_spec.override spec ~reset_to:vdd in
  let cs_n = reg cs_spec (reg cs_spec i.cs_n) in
  let active = ~:cs_n in
  let sck_prev = reg spec sck in
  let rise = active &: sck &: ~:sck_prev in
  let fall = active &: ~:sck &: sck_prev in
  let module V = Always.Variable in
  let hdr = V.reg spec ~width:6 in
  (* rising edges in the header, 0 to 32 *)
  let data = V.reg spec ~width:1 in
  let ignore_ = V.reg spec ~width:1 in
  let bitn = V.reg spec ~width:5 in
  let sin = V.reg spec ~width:32 in
  let cmd = V.reg spec ~width:8 in
  let addr = V.reg spec ~width:16 in
  let wr = V.wire ~default:gnd in
  let rd = V.wire ~default:gnd in
  let rd_addr = V.wire ~default:(zero 16) in
  let wdata = V.wire ~default:(zero 32) in
  let rbuf = V.reg spec ~width:32 in
  let sout = V.reg spec ~width:32 in
  let miso = V.reg spec ~width:1 in
  let consume = V.wire ~default:gnd in
  let sin_next = lsbs sin.value @: mosi in
  let is_read = cmd.value ==:. cmd_read in
  let next_addr = mux2 (fifo_port addr.value) addr.value (addr.value +:. 1) in
  Always.(
    compile
      [ if_
          (~:active)
          [ hdr <--. 0
          ; data <--. 0
          ; ignore_ <--. 0
          ; bitn <--. 0
          ; cmd <--. 0
          ; miso <--. 0
          ]
          [ when_ i.rvalid [ rbuf <-- i.rdata ]
          ; when_
              (rise &: ~:(ignore_.value))
              [ sin <-- sin_next
              ; if_
                  (~:(data.value))
                  [ hdr <-- hdr.value +:. 1
                  ; when_
                      (hdr.value ==:. 7)
                      [ cmd <-- sel_bottom sin_next 8
                      ; unless
                          (sel_bottom sin_next 8
                           ==:. cmd_write
                           |: (sel_bottom sin_next 8 ==:. cmd_read))
                          [ ignore_ <--. 1 ]
                      ]
                  ; when_
                      (hdr.value ==:. 23)
                      [ addr <-- sel_bottom sin_next 16
                      ; if_
                          is_read
                          [ rd <--. 1; rd_addr <-- sel_bottom sin_next 16 ]
                          [ data <--. 1 ]
                      ]
                  ; when_ (hdr.value ==:. 31) [ data <--. 1 ]
                  ]
                  [ bitn <-- bitn.value +:. 1
                  ; when_ (is_read &: (bitn.value ==:. 0)) [ consume <--. 1 ]
                  ; when_
                      (~:is_read &: (bitn.value ==:. 31))
                      [ wr <--. 1; wdata <-- sin_next; addr <-- next_addr ]
                  ; when_
                      (is_read &: (bitn.value ==:. 23))
                      [ rd <--. 1; rd_addr <-- next_addr; addr <-- next_addr ]
                  ]
              ]
          ; when_
              (fall &: data.value &: is_read)
              [ if_
                  (bitn.value ==:. 0)
                  [ miso <-- msb rbuf.value; sout <-- lsbs rbuf.value @: gnd ]
                  [ miso <-- msb sout.value; sout <-- lsbs sout.value @: gnd ]
              ]
          ]
      ]);
  (* [addr] on the bus: the write's address before the increment, or the
     read's target. *)
  let bus_addr = mux2 rd.value rd_addr.value addr.value in
  { O.wr = wr.value
  ; rd = rd.value
  ; addr = bus_addr
  ; wdata = wdata.value
  ; miso = miso.value
  ; active
  ; consume = consume.value
  }
;;
