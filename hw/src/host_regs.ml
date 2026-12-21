(* Host register map (docs/host-interface.md section 3): turns word reads and
   writes from [Host_spi] into engine block commands, config writes, FIFO
   access, program memory access and global registers.

   Timing: a write acts in the clock of [wr]. A read returns [rvalid] with
   [rdata] one clock after [rd], with two exceptions. Program memory waits for
   the memory port (up to 4 clocks, then gives up and returns 0). Engine
   registers wait for the engine's next slot (1 to 4 clocks), because its
   state is only at the read point then; [addr] must hold until [rvalid]. The crossbar
   ([Crossbar]) holds its own registers; this map decodes their addresses.
   Lane config (0x1200 + 0x80 l, D-27) is write-only and reads as 0. The data
   SRAM window is not built yet and reads as 0. *)

open! Core
open! Hardcaml
open! Signal

(* "CH" and interface version 2: the v1.4 chip (host-interface.md 3.3, D-28). *)
let id = 0x4348_0002
let pm_tries = 4

(* The engine block inputs this map drives. *)
module Host_side = struct
  type 'a t =
    { cfg_we : 'a
    ; cfg_engine : 'a [@bits 2]
    ; cfg_addr : 'a [@bits 2]
    ; cfg_data : 'a [@bits 32]
    ; start : 'a [@bits 4]
    ; stop : 'a [@bits 4]
    ; resume : 'a [@bits 4]
    ; sticky_clear : 'a [@bits 4]
    ; fifo_clear : 'a [@bits 4]
    ; tx_push : 'a [@bits 4]
    ; tx_data : 'a [@bits 32]
    ; rx_pop : 'a [@bits 4]
    ; pm_we : 'a
    ; pm_re : 'a
    ; pm_addr : 'a [@bits 10]
    ; pm_data : 'a [@bits 32]
    ; host_flag_set : 'a [@bits 8]
    ; host_flag_clr : 'a [@bits 8]
    ; dbg_engine : 'a [@bits 2]
    ; dbg_reg : 'a [@bits 3]
    }
  [@@deriving hardcaml]
end

type t =
  { host : Signal.t Host_side.t
  ; xbar_we : Signal.t (* write to crossbar register [addr 4:0] *)
  ; lcfg_we : Signal.t (* write to lane [lcfg_lane] config [lcfg_addr] *)
  ; lcfg_lane : Signal.t
  ; lcfg_addr : Signal.t
  ; rvalid : Signal.t
  ; rdata : Signal.t
  ; irq : Signal.t
  }

let create
  ~clock
  ~clear
  ~(bus : Signal.t Host_spi.O.t)
  ~(eb : Signal.t Engine_block.O.t)
  ~xbar_rdata
  =
  let spec = Reg_spec.create ~clock ~reset:clear () in
  let addr = bus.addr in
  let wr = bus.wr in
  let rd = bus.rd in
  let in_pm = select addr 15 10 ==:. 0 in
  let in_eng = select addr 15 8 ==:. 0x10 in
  let in_glob = select addr 15 4 ==:. 0x140 in
  let in_xbar = select addr 15 5 ==:. 0x1100 / 32 in
  let e = select addr 7 6 in
  let off = select addr 5 0 in
  let goff = select addr 3 0 in
  let onehot_e = binary_to_onehot e in
  let eng_wr k = wr &: in_eng &: (off ==:. k) in
  (* An engine register read waits until the slot belongs to engine [e]. *)
  let eng_wait = wire 1 in
  let eng_go = eng_wait &: (eb.trace_engine ==: e) in
  eng_wait <== reg spec (rd &: in_eng |: (eng_wait &: ~:eng_go));
  let glob_wr k = wr &: in_glob &: (goff ==:. k) in
  let pulses k bit = mux2 (eng_wr k &: Signal.bit bus.wdata bit) onehot_e (zero 4) in
  let rx_empty_e = mux e (bits_lsb eb.rx_empty) in
  (* RX_FIFO reads look at the head early and pop it only when the word's
     first bit goes out on MISO ([bus.consume]); a frame that ends first pops
     nothing (B-01). *)
  let rx_peek = eng_go &: (off ==:. 0x21) &: ~:rx_empty_e in
  let rx_pend = wire 1 in
  let rx_pend_e = reg spec ~enable:rx_peek e in
  let rx_take = bus.consume &: rx_pend in
  rx_pend
  <== reg_fb spec ~width:1 ~f:(fun p ->
    mux2 (~:(bus.active)) gnd (mux2 rx_peek vdd (mux2 rx_take gnd p)));
  let tx_full_e = mux e (bits_lsb eb.tx_full) in
  (* Program memory: a request held until the port grants it, or dropped
     after [pm_tries] clocks. *)
  let pm_req = wr &: in_pm |: (rd &: in_pm) in
  let pm_busy_req = Always.Variable.reg spec ~width:1 in
  let pm_is_write = Always.Variable.reg spec ~width:1 in
  let pm_addr = Always.Variable.reg spec ~width:10 in
  let pm_data = Always.Variable.reg spec ~width:32 in
  let pm_left = Always.Variable.reg spec ~width:3 in
  let pm_read_done = Always.Variable.reg spec ~width:1 in
  let pm_timeout = Always.Variable.wire ~default:gnd in
  Always.(
    compile
      [ pm_read_done <--. 0
      ; if_
          pm_req
          [ pm_busy_req <--. 1
          ; pm_is_write <-- wr
          ; pm_addr <-- select addr 9 0
          ; pm_data <-- bus.wdata
          ; pm_left <--. pm_tries
          ]
          [ when_
              pm_busy_req.value
              [ if_
                  eb.pm_ack
                  [ pm_busy_req <--. 0; pm_read_done <-- ~:(pm_is_write.value) ]
                  [ pm_left <-- pm_left.value -:. 1
                  ; when_
                      (pm_left.value ==:. 1)
                      [ pm_busy_req <--. 0; pm_timeout <--. 1 ]
                  ]
              ]
          ]
      ]);
  let pm_dropped_write = pm_timeout.value &: pm_is_write.value in
  let pm_dropped_read = pm_timeout.value &: ~:(pm_is_write.value) in
  (* Global registers *)
  let irq_mask = reg spec ~enable:(glob_wr 4) (select bus.wdata 3 0) in
  let host_status_clear = glob_wr 7 in
  let sticky set =
    reg_fb spec ~width:1 ~f:(fun v -> mux2 host_status_clear gnd (v |: set))
  in
  let pm_busy = sticky pm_dropped_write in
  let tx_drop = sticky (eng_wr 0x20 &: tx_full_e) in
  let irq_status = uresize eb.rx_overflow 4 @: zero 4 @: eb.irq in
  (* Reads that answer in one clock *)
  let fifo_status =
    concat_msb
      [ rx_empty_e
      ; tx_full_e
      ; mux e eb.rx_level
      ; mux e eb.tx_level
      ]
  in
  let eng_rdata =
    mux
      off
      (List.init 64 ~f:(fun k ->
         if k < 4
         then eb.slot_cfg
         else if k >= 0x10 && k < 0x18
         then eb.slot_dbg
         else if k = 0x21
         then mux2 rx_empty_e (zero 32) eb.slot_rx
         else if k = 0x22
         then uresize fifo_status 32
         else zero 32))
  in
  let glob_rdata =
    mux
      goff
      [ of_int ~width:32 id
      ; uresize eb.flags 32
      ; zero 32
      ; zero 32
      ; uresize irq_mask 32
      ; uresize irq_status 32
      ; eb.cycles
      ; uresize (tx_drop @: pm_busy) 32
      ]
  in
  let fast_rdata =
    mux2 in_eng eng_rdata (mux2 in_glob glob_rdata (mux2 in_xbar xbar_rdata (zero 32)))
  in
  (* One answer register. A program memory read's data is on [pm_rdata] in
     the clock after the grant ([pm_read_done]), and is captured there. *)
  let fast_rd = rd &: ~:in_pm &: ~:in_eng |: eng_go in
  let answer = fast_rd |: pm_read_done.value |: pm_dropped_read in
  let rvalid = reg spec answer in
  let rdata =
    reg
      spec
      ~enable:answer
      (mux2 fast_rd fast_rdata (mux2 pm_read_done.value eb.pm_rdata (zero 32)))
  in
  let host =
    { Host_side.cfg_we = wr &: in_eng &: (select off 5 2 ==:. 0)
    ; cfg_engine = e
    ; cfg_addr = select off 1 0
    ; cfg_data = bus.wdata
    ; start = pulses 0x08 0
    ; stop = pulses 0x08 1
    ; resume = pulses 0x08 2
    ; fifo_clear = pulses 0x08 3
    ; sticky_clear = pulses 0x08 4
    ; tx_push = mux2 (eng_wr 0x20) onehot_e (zero 4)
    ; tx_data = bus.wdata
    ; rx_pop = mux2 rx_take (binary_to_onehot rx_pend_e) (zero 4)
    ; pm_we = pm_busy_req.value &: pm_is_write.value
    ; pm_re = pm_busy_req.value &: ~:(pm_is_write.value)
    ; pm_addr = pm_addr.value
    ; pm_data = pm_data.value
    ; host_flag_set = mux2 (glob_wr 2) (select bus.wdata 7 0) (zero 8)
    ; host_flag_clr = mux2 (glob_wr 3) (select bus.wdata 7 0) (zero 8)
    ; dbg_engine = e
    ; dbg_reg = select off 2 0
    }
  in
  let in_lane = select addr 15 8 ==:. 0x12 in
  { host
  ; xbar_we = wr &: in_xbar
  ; (* LCFG0-LCFG12; the lane ignores 7 and 13 to 15 (host-interface.md 3.5) *)
    lcfg_we = wr &: in_lane &: (select addr 6 4 ==:. 0)
  ; lcfg_lane = bit addr 7
  ; lcfg_addr = select addr 3 0
  ; rvalid; rdata; irq = reduce ~f:( |: ) (bits_lsb (eb.irq &: irq_mask)) }
;;
