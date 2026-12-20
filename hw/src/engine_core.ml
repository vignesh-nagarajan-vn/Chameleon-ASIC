(* The engine block with its two lanes (architecture.md sections 3.1 and 4).
   The block's [lane0] and [lane1] status inputs are fed from the lanes, so
   those input ports are unused here; with [~stub_lanes:true] they drive the
   engines instead, which the engine tests use to inject lane status. The
   lane lines go to the crossbar (section 5), which is not built yet. *)

open! Core
open! Hardcaml
open! Signal
open Engine

module I = struct
  type 'a t =
    { core : 'a Engine_block.I.t [@rtlprefix ""]
    ; lcfg_we : 'a
    ; lcfg_lane : 'a
    ; lcfg_addr : 'a [@bits 3]
    ; lcfg_data : 'a [@bits 32]
    ; lane_rx_p : 'a [@bits 2]
    ; lane_rx_n : 'a [@bits 2]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { core : 'a Engine_block.O.t [@rtlprefix ""]
    ; lane_tx_p : 'a [@bits 2]
    ; lane_tx_n : 'a [@bits 2]
    ; lane_tx_oe : 'a [@bits 2]
    ; lane0 : 'a Lane_status.t [@rtlprefix "ls0_"]
    ; lane1 : 'a Lane_status.t [@rtlprefix "ls1_"]
    }
  [@@deriving hardcaml]
end

let create_full ?(stub_lanes = false) ~pmem_dout (i : _ I.t) =
  let st0 = Lane_status.Of_signal.wires () in
  let st1 = Lane_status.Of_signal.wires () in
  let core_i = if stub_lanes then i.core else { i.core with lane0 = st0; lane1 = st1 } in
  let core, ctxs, cycles = Engine_block.create_full ~pmem_dout core_i in
  let lanes =
    Lanes.create
      { Lanes.I.clock = i.core.clock
      ; clear = i.core.clear
      ; lcfg_we = i.lcfg_we
      ; lcfg_lane = i.lcfg_lane
      ; lcfg_addr = i.lcfg_addr
      ; lcfg_data = i.lcfg_data
      ; cmd = core.lane_cmd
      ; rx_p = i.lane_rx_p
      ; rx_n = i.lane_rx_n
      }
  in
  Lane_status.Of_signal.assign st0 lanes.lane0;
  Lane_status.Of_signal.assign st1 lanes.lane1;
  let o =
    { O.core
    ; lane_tx_p = lanes.tx_p
    ; lane_tx_n = lanes.tx_n
    ; lane_tx_oe = lanes.tx_oe
    ; lane0 = lanes.lane0
    ; lane1 = lanes.lane1
    }
  in
  o, ctxs, cycles
;;

(* Synthesis view: with the SRAM data as an input port. *)
module Synth = struct
  module I = struct
    type 'a t =
      { core : 'a I.t [@rtlprefix ""]
      ; pmem_dout : 'a [@bits 32]
      }
    [@@deriving hardcaml]
  end

  module O = O

  let module_name = "chameleon_engine_core"

  let create (i : _ I.t) =
    let o, _, _ = create_full ~pmem_dout:i.pmem_dout i.core in
    o
  ;;
end
