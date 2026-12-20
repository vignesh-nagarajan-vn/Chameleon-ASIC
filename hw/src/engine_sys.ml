(* Engine block, lanes and the behavioral program memory: the unit the RTL tests
   and, later, block-level lockstep simulation drive. Outputs add a view of
   every engine context so tests can check architectural state at
   any clock. *)

open! Core
open! Hardcaml
open! Signal
open Engine

module I = Engine_core.I

module O = struct
  type 'a t =
    { core : 'a Engine_block.O.t [@rtlprefix ""]
    ; lane_tx_p : 'a [@bits 2]
    ; lane_tx_n : 'a [@bits 2]
    ; lane_tx_oe : 'a [@bits 2]
    ; lane0 : 'a Lane_status.t [@rtlprefix "ls0_"]
    ; lane1 : 'a Lane_status.t [@rtlprefix "ls1_"]
    ; ctx0 : 'a Ctx.t [@rtlprefix "ctx0_"]
    ; ctx1 : 'a Ctx.t [@rtlprefix "ctx1_"]
    ; ctx2 : 'a Ctx.t [@rtlprefix "ctx2_"]
    ; ctx3 : 'a Ctx.t [@rtlprefix "ctx3_"]
    }
  [@@deriving hardcaml]
end

let module_name = "chameleon_engine_sys"

(* [~stub_lanes:true]: the engines see the [lane0] and [lane1] status
   inputs instead of the lanes (Engine_core). *)
let create ?stub_lanes (i : _ I.t) : _ O.t =
  let pmem_dout = wire 32 in
  let o, ctxs, _cycles = Engine_core.create_full ?stub_lanes ~pmem_dout i in
  let core = o.core in
  let mem =
    Prog_mem.create
      { Prog_mem.I.clock = i.core.clock
      ; men = core.pmem_men
      ; wen = core.pmem_wen
      ; ren = core.pmem_ren
      ; addr = core.pmem_addr
      ; din = core.pmem_din
      }
  in
  pmem_dout <== mem.dout;
  match ctxs with
  | [ ctx0; ctx1; ctx2; ctx3 ] ->
    { O.core
    ; lane_tx_p = o.lane_tx_p
    ; lane_tx_n = o.lane_tx_n
    ; lane_tx_oe = o.lane_tx_oe
    ; lane0 = o.lane0
    ; lane1 = o.lane1
    ; ctx0
    ; ctx1
    ; ctx2
    ; ctx3
    }
  | _ -> assert false
;;
