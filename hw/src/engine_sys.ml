(* Engine block plus the behavioral program memory: the unit the RTL tests
   and, later, block-level lockstep simulation drive. Outputs add a view of
   every engine context and CYCLES so tests can check architectural state at
   any clock. *)

open! Core
open! Hardcaml
open! Signal
open Engine

module I = Engine_block.I

module O = struct
  type 'a t =
    { core : 'a Engine_block.O.t [@rtlprefix ""]
    ; ctx0 : 'a Ctx.t [@rtlprefix "ctx0_"]
    ; ctx1 : 'a Ctx.t [@rtlprefix "ctx1_"]
    ; ctx2 : 'a Ctx.t [@rtlprefix "ctx2_"]
    ; ctx3 : 'a Ctx.t [@rtlprefix "ctx3_"]
    ; cycles : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

let module_name = "chameleon_engine_sys"

let create (i : _ I.t) : _ O.t =
  let pmem_dout = wire 32 in
  let core, ctxs, cycles = Engine_block.create_full ~pmem_dout i in
  let mem =
    Prog_mem.create
      { Prog_mem.I.clock = i.clock
      ; men = core.pmem_men
      ; wen = core.pmem_wen
      ; ren = core.pmem_ren
      ; addr = core.pmem_addr
      ; din = core.pmem_din
      }
  in
  pmem_dout <== mem.dout;
  match ctxs with
  | [ ctx0; ctx1; ctx2; ctx3 ] -> { O.core; ctx0; ctx1; ctx2; ctx3; cycles }
  | _ -> assert false
;;
