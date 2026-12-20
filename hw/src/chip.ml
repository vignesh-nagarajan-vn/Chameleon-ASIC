(* The chip: host SPI interface, register map, engine block with its two lanes, program
   memory, on the Tiny Tapeout pins ([Top.I], [Top.O]). Generated as the Tiny
   Tapeout top module tt_um_vignesh_nagarajan_vn_chameleon.

   Program memory is the IHP macro RM_IHPSG13_1P_1024x32_c2_bm_bist, instance
   "sram" (the name src/config.json will refer to), or the behavioral model
   [Prog_mem] for Hardcaml simulation.

   Pins (docs/host-interface.md section 1 for the host pins):
     ui_in[7:5]   HOST_CS_N, HOST_SCK, HOST_MOSI
     uo_out[7:6]  HOST_MISO, HOST_IRQ
   Every other pin goes through [Crossbar]. Its reset map puts engine 0 on
   uo_out[5:0], engine 1 on uio, and {uio_in[2:0], ui_in[4:0]} on every
   engine's inputs.
   Latency (architecture.md section 5): an engine pin written in slot clock
   c reaches the pad at c + 2 (engine register, then this output register),
   and a pad value present at c - 3 is seen by an engine sampling at c (2
   synchronizer flops and one register). *)

open! Core
open! Hardcaml
open! Signal

let module_name = Top.module_name
let sram_name = "RM_IHPSG13_1P_1024x32_c2_bm_bist"
let sram_instance = "sram"

module I = Top.I
module O = Top.O

type memory =
  | Behavioral
  | Macro

let sram ~clock (p : Signal.t Prog_mem.I.t) =
  let outputs =
    Instantiation.create
      ()
      ~name:sram_name
      ~instance:sram_instance
      ~inputs:
        [ "A_CLK", clock
        ; "A_MEN", p.men
        ; "A_WEN", p.wen
        ; "A_REN", p.ren
        ; "A_ADDR", p.addr
        ; "A_DIN", p.din
        ; "A_DLY", vdd (* tied high, per the macro datasheet *)
        ; "A_BM", ones 32
        ; "A_BIST_CLK", gnd
        ; "A_BIST_EN", gnd
        ; "A_BIST_MEN", gnd
        ; "A_BIST_WEN", gnd
        ; "A_BIST_REN", gnd
        ; "A_BIST_ADDR", zero 10
        ; "A_BIST_DIN", zero 32
        ; "A_BIST_BM", zero 32
        ]
      ~outputs:[ "A_DOUT", 32 ]
  in
  Map.find_exn outputs "A_DOUT"
;;

let create ?(memory = Macro) (i : _ I.t) : _ O.t =
  let clock = i.clk in
  let clear = ~:(Top.synchronize ~clock i.rst_n) in
  let spec = Reg_spec.create ~clock ~reset:clear () in
  let rvalid = wire 1 in
  let rdata = wire 32 in
  let spi =
    Host_spi.create
      { Host_spi.I.clock
      ; clear
      ; sck = bit i.ui_in 6
      ; mosi = bit i.ui_in 5
      ; cs_n = bit i.ui_in 7
      ; rvalid
      ; rdata
      }
  in
  let eb = Engine_block.O.Of_signal.wires () in
  let xbar_rdata = wire 32 in
  let lane_value = wire 4 in
  let lane_oe = wire 4 in
  let regs = Host_regs.create ~clock ~clear ~bus:spi ~eb ~xbar_rdata in
  rvalid <== regs.rvalid;
  rdata <== regs.rdata;
  let h = regs.host in
  let xbar =
    Crossbar.create
      { Crossbar.I.clock
      ; clear
      ; we = regs.xbar_we
      ; addr = select spi.addr 4 0
      ; wdata = spi.wdata
      ; pads = i.uio_in @: select i.ui_in 4 0
      ; pins_out = eb.pins_out
      ; pins_oe = eb.pins_oe
      ; lane_value = lane_value
      ; lane_oe = lane_oe
      }
  in
  xbar_rdata <== xbar.rdata;
  let lane_idle = Engine.Lane_status.map Engine.Lane_status.port_widths ~f:zero in
  let pmem_dout = wire 32 in
  let o, _, _ =
    Engine_core.create_full
      ~pmem_dout
      { Engine_core.I.core =
          { Engine_block.I.clock
      ; clear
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
      ; pins_in = xbar.pins_in
      ; lane0 = lane_idle
      ; lane1 = lane_idle
      ; dbg_engine = h.dbg_engine
      ; dbg_reg = h.dbg_reg
      }
      ; lcfg_we = regs.lcfg_we
      ; lcfg_lane = regs.lcfg_lane
      ; lcfg_addr = regs.lcfg_addr
      ; lcfg_data = spi.wdata
      ; lane_rx_p = bit xbar.lane_rx 2 @: bit xbar.lane_rx 0
      ; lane_rx_n = bit xbar.lane_rx 3 @: bit xbar.lane_rx 1
      }
  in
  let core = o.core in
  Engine_block.O.Of_signal.assign eb core;
  (* Crossbar lane sources 32 to 35: lane 0 p, n, lane 1 p, n. *)
  lane_value
  <== concat_lsb
        [ bit o.lane_tx_p 0; bit o.lane_tx_n 0; bit o.lane_tx_p 1; bit o.lane_tx_n 1 ];
  lane_oe
  <== concat_lsb
        [ bit o.lane_tx_oe 0; bit o.lane_tx_oe 0; bit o.lane_tx_oe 1; bit o.lane_tx_oe 1 ];
  let mem_in =
    { Prog_mem.I.clock
    ; men = core.pmem_men
    ; wen = core.pmem_wen
    ; ren = core.pmem_ren
    ; addr = core.pmem_addr
    ; din = core.pmem_din
    }
  in
  pmem_dout
  <== (match memory with
       | Macro -> sram ~clock mem_in
       | Behavioral -> (Prog_mem.create mem_in).dout);
  let uo_out = (gnd @: reg spec regs.irq @: xbar.uo) |: (spi.miso @: zero 7) in
  { O.uo_out; uio_out = xbar.uio_out; uio_oe = xbar.uio_oe }
;;
