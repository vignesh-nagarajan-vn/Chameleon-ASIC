(* A 4-entry, 32-bit FIFO in flops, used for each engine's TX and RX queues.

   Timing: a push or pop in clock c changes [empty], [full], [level] and [head]
   from clock c + 1. A push when full and a pop when empty are ignored. A push
   and a pop in the same clock both happen. [flush] empties the FIFO and wins
   over a push in the same clock. Every register has a reset value. *)

open! Core
open! Hardcaml
open! Signal

let depth = 4

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; flush : 'a
    ; push : 'a
    ; push_data : 'a [@bits 32]
    ; pop : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { empty : 'a
    ; full : 'a
    ; level : 'a [@bits 3]
    ; head : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~clear:i.clear () in
  let level = wire 3 in
  let empty = level ==:. 0 in
  let full = level ==:. depth in
  let do_push = i.push &: ~:full in
  let do_pop = i.pop &: ~:empty in
  let flush_or v = mux2 i.flush (zero (width v)) v in
  let wr_ptr = reg_fb spec ~width:2 ~f:(fun p -> flush_or (mux2 do_push (p +:. 1) p)) in
  let rd_ptr = reg_fb spec ~width:2 ~f:(fun p -> flush_or (mux2 do_pop (p +:. 1) p)) in
  level
  <== reg_fb spec ~width:3 ~f:(fun l ->
    flush_or
      (mux2 (do_push &: ~:do_pop) (l +:. 1) (mux2 (do_pop &: ~:do_push) (l -:. 1) l)));
  let entries =
    List.init depth ~f:(fun k ->
      reg spec ~enable:(do_push &: (wr_ptr ==:. k)) i.push_data)
  in
  { O.empty; full; level; head = mux rd_ptr entries }
;;
