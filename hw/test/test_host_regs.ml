(* Host register map (docs/host-interface.md section 3), driven at the word
   bus that Host_spi produces, with the engine block and the behavioral
   program memory behind it. Expected values worked out by hand. *)

open! Core
open! Hardcaml
open! Signal
open Chameleon_hw
module A = Asm

module Bus_sys = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; clear : 'a
      ; wr : 'a
      ; rd : 'a
      ; addr : 'a [@bits 16]
      ; wdata : 'a [@bits 32]
      ; active : 'a
      ; consume : 'a
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { rvalid : 'a
      ; rdata : 'a [@bits 32]
      ; irq : 'a
      ; pins_out0 : 'a [@bits 8]
      ; state0 : 'a [@bits 3]
      }
    [@@deriving hardcaml]
  end

  let create (i : _ I.t) : _ O.t =
    let bus =
      { Host_spi.O.wr = i.wr
      ; rd = i.rd
      ; addr = i.addr
      ; wdata = i.wdata
      ; miso = gnd
      ; active = i.active
      ; consume = i.consume
      }
    in
    let eb_o = Engine_block.O.Of_signal.wires () in
    let regs = Host_regs.create ~clock:i.clock ~clear:i.clear ~bus ~eb:eb_o ~xbar_rdata:(zero 32) in
    let h = regs.host in
    let lane_idle = Engine.Lane_status.map Engine.Lane_status.port_widths ~f:zero in
    let ebi =
      { Engine_block.I.clock = i.clock
      ; clear = i.clear
      ; cfg_we = h.cfg_we
      ; cfg_engine = h.cfg_engine
      ; cfg_addr = h.cfg_addr
      ; cfg_data = h.cfg_data
      ; start = h.start
      ; stop = h.stop
      ; resume = h.resume
      ; sticky_clear = h.sticky_clear
      ; fifo_clear = h.fifo_clear
      ; tx_push = h.tx_push
      ; tx_data = h.tx_data
      ; rx_pop = h.rx_pop
      ; pm_we = h.pm_we
      ; pm_re = h.pm_re
      ; pm_addr = h.pm_addr
      ; pm_data = h.pm_data
      ; host_flag_set = h.host_flag_set
      ; host_flag_clr = h.host_flag_clr
      ; pins_in = List.init 4 ~f:(fun _ -> zero 8)
      ; lane0 = lane_idle
      ; lane1 = lane_idle
      ; dbg_engine = h.dbg_engine
      ; dbg_reg = h.dbg_reg
      }
    in
    let sys =
      Engine_sys.create
        ~stub_lanes:true
        { Engine_core.I.core = ebi
        ; lcfg_we = gnd
        ; lcfg_lane = gnd
        ; lcfg_addr = zero 4
        ; lcfg_data = zero 32
        ; lane_rx_p = zero 2
        ; lane_rx_n = zero 2
        }
    in
    Engine_block.O.Of_signal.assign eb_o sys.core;
    { O.rvalid = regs.rvalid
    ; rdata = regs.rdata
    ; irq = regs.irq
    ; pins_out0 = List.hd_exn sys.core.pins_out
    ; state0 = List.hd_exn sys.core.state
    }
  ;;
end

module Sim = Cyclesim.With_interface (Bus_sys.I) (Bus_sys.O)

let set r v = r := Bits.of_int ~width:(Bits.width !r) v
let get r = Bits.to_int !r

let create () =
  let sim = Sim.create Bus_sys.create in
  let (i : _ Bus_sys.I.t) = Cyclesim.inputs sim in
  i.clear := Bits.vdd;
  Cyclesim.reset sim;
  i.clear := Bits.gnd;
  i.active := Bits.vdd;
  sim
;;

(* Bus accesses are spaced 8 clocks apart, far closer than SPI ever does. *)
let gap = 8

let write sim addr w =
  let (i : _ Bus_sys.I.t) = Cyclesim.inputs sim in
  set i.wr 1;
  set i.addr addr;
  set i.wdata w;
  Cyclesim.cycle sim;
  set i.wr 0;
  for _ = 2 to gap do
    Cyclesim.cycle sim
  done
;;

(* Returns the word, or None if no rvalid came within [gap] clocks. *)
let read sim addr =
  let (i : _ Bus_sys.I.t) = Cyclesim.inputs sim in
  let (o : _ Bus_sys.O.t) = Cyclesim.outputs ~clock_edge:Before sim in
  set i.rd 1;
  set i.addr addr;
  Cyclesim.cycle sim;
  set i.rd 0;
  let got = ref None in
  for _ = 2 to gap do
    Cyclesim.cycle sim;
    if get o.rvalid = 1 && Option.is_none !got then got := Some (get o.rdata)
  done;
  (* The word's first bit goes out on MISO: Host_spi pulses [consume]. *)
  set i.consume 1;
  Cyclesim.cycle sim;
  set i.consume 0;
  !got
;;

let idle sim n =
  for _ = 1 to n do
    Cyclesim.cycle sim
  done
;;

let show sim name addr =
  match read sim addr with
  | Some w -> printf "%-12s %08x\n" name w
  | None -> printf "%-12s no answer\n" name
;;

let eng e off = 0x1000 + (0x40 * e) + off
let glob off = 0x1400 + off

let%expect_test "ID, unmapped and config registers" =
  let sim = create () in
  show sim "ID" (glob 0);
  show sim "unmapped" 0x0800;
  show sim "crossbar" 0x1100;
  show sim "CFG1 reset" (eng 2 1);
  write sim (eng 2 1) 0x0123_0045;
  (* bits 11, 15:14, 19 and 23 are not stored *)
  write sim (eng 2 3) 0x0071_3ABF;
  show sim "CFG1 e2" (eng 2 1);
  show sim "CFG3 e2" (eng 2 3);
  show sim "CFG1 e1" (eng 1 1);
  [%expect {|
    ID           43480002
    unmapped     00000000
    crossbar     00000000
    CFG1 reset   03ff0000
    CFG1 e2      01230045
    CFG3 e2      007132bf
    CFG1 e1      03ff0000
    |}]
;;

let%expect_test "program memory write and read back; PM_BUSY when all engines run" =
  let sim = create () in
  write sim 0x0010 0xFEED_0010;
  write sim 0x0011 0xFEED_0011;
  show sim "pm 0x10" 0x0010;
  show sim "pm 0x11" 0x0011;
  show sim "HOST_STATUS" (glob 7);
  (* Park all four engines in a loop at 0x20 and start them. *)
  write sim 0x0020 (A.jmp 0x20);
  for e = 0 to 3 do
    write sim (eng e 0) 0x20
  done;
  for e = 0 to 3 do
    write sim (eng e 8) 1
  done;
  show sim "state e0" (eng 0 0x15);
  write sim 0x0010 0xBAD;
  show sim "HOST_STATUS" (glob 7);
  show sim "pm read" 0x0011;
  (* Stop engine 3: its slot frees the port again. *)
  write sim (eng 3 8) 2;
  show sim "pm 0x10" 0x0010;
  write sim (glob 7) 0;
  show sim "HOST_STATUS" (glob 7);
  [%expect {|
    pm 0x10      feed0010
    pm 0x11      feed0011
    HOST_STATUS  00000000
    state e0     00000001
    HOST_STATUS  00000001
    pm read      00000000
    pm 0x10      feed0010
    HOST_STATUS  00000000
    |}]
;;

let%expect_test "FIFO ports, FIFO_STATUS and TX_DROP" =
  let sim = create () in
  show sim "status" (eng 1 0x22);
  write sim (eng 1 0x20) 0xAAAA;
  write sim (eng 1 0x20) 0xBBBB;
  show sim "status" (eng 1 0x22);
  write sim (eng 1 0x20) 0xCCCC;
  show sim "HOST_STATUS" (glob 7);
  show sim "rx empty" (eng 1 0x21);
  (* An engine that echoes each TX word into its RX FIFO. *)
  write sim 0x0000 (A.pull ());
  write sim 0x0001 (A.mov Isa.mov_dst_isr Isa.mov_src_osr);
  write sim 0x0002 (A.push ());
  write sim 0x0003 (A.jmp 0);
  write sim (eng 1 8) 1;
  idle sim 64;
  show sim "status" (eng 1 0x22);
  (* A read fetched early whose frame ends before the word starts on MISO
     pops nothing (B-01). *)
  let (i : _ Bus_sys.I.t) = Cyclesim.inputs sim in
  set i.rd 1;
  set i.addr (eng 1 0x21);
  Cyclesim.cycle sim;
  set i.rd 0;
  idle sim gap;
  set i.active 0;
  Cyclesim.cycle sim;
  set i.active 1;
  show sim "status" (eng 1 0x22);
  show sim "rx" (eng 1 0x21);
  show sim "rx" (eng 1 0x21);
  show sim "rx" (eng 1 0x21);
  show sim "status" (eng 1 0x22);
  [%expect {|
    status       00000020
    status       00000032
    HOST_STATUS  00000002
    rx empty     00000000
    status       00000008
    status       00000008
    rx           0000aaaa
    rx           0000bbbb
    rx           00000000
    status       00000020
    |}]
;;

let%expect_test "flags, IRQ_STATUS, IRQ_MASK, CYCLES" =
  let sim = create () in
  write sim (glob 2) 0x90;
  write sim (glob 3) 0x10;
  show sim "FLAGS" (glob 1);
  write sim 0x0000 (A.evt Isa.evt_irq 0x07);
  write sim 0x0001 (A.halt ());
  write sim (eng 0 8) 1;
  idle sim 16;
  show sim "IRQ_STATUS" (glob 5);
  let (o : _ Bus_sys.O.t) = Cyclesim.outputs sim in
  printf "irq pin, mask 0: %d\n" (get o.irq);
  write sim (glob 4) 0x1;
  printf "irq pin, mask 1: %d\n" (get o.irq);
  show sim "IRQ code" (eng 0 0x17);
  write sim (eng 0 8) 0x10;
  printf "irq pin after sticky clear: %d\n" (get o.irq);
  let c0 = Option.value_exn (read sim (glob 6)) in
  let c1 = Option.value_exn (read sim (glob 6)) in
  printf "CYCLES advances by %d per read\n" (c1 - c0);
  [%expect {|
    FLAGS        00000080
    IRQ_STATUS   00000001
    irq pin, mask 0: 0
    irq pin, mask 1: 1
    IRQ code     00000700
    irq pin after sticky clear: 0
    CYCLES advances by 9 per read
    |}]
;;
