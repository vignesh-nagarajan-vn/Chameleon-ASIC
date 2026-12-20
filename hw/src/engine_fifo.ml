(* A 32-bit FIFO in flops, used for each engine's TX and RX queues. It is
   [depth] = 2 entries deep (decision D-20, architecture.md section 3).

   Timing: a push or pop in clock c changes [empty], [full], [level] and [head]
   from clock c + 1. A push when full and a pop when empty are ignored. A push
   and a pop in the same clock both happen. [flush] empties the FIFO and wins
   over a push in the same clock. Every register has a reset value. *)

open! Core
open! Hardcaml
open! Signal

let depth = 2
let ptr_bits = Int.ceil_log2 depth
let level_bits = Int.ceil_log2 (depth + 1)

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
    ; level : 'a [@bits level_bits]
    ; head : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~reset:i.clear () in
  let level = wire level_bits in
  let empty = level ==:. 0 in
  let full = level ==:. depth in
  let do_push = i.push &: ~:full in
  let do_pop = i.pop &: ~:empty in
  let flush_or v = mux2 i.flush (zero (width v)) v in
  (* depth is a power of two, so the pointers wrap on their own *)
  let wr_ptr = reg_fb spec ~width:ptr_bits ~f:(fun p -> flush_or (mux2 do_push (p +:. 1) p)) in
  let rd_ptr = reg_fb spec ~width:ptr_bits ~f:(fun p -> flush_or (mux2 do_pop (p +:. 1) p)) in
  level
  <== reg_fb spec ~width:level_bits ~f:(fun l ->
    flush_or
      (mux2 (do_push &: ~:do_pop) (l +:. 1) (mux2 (do_pop &: ~:do_push) (l -:. 1) l)));
  let entries =
    List.init depth ~f:(fun k ->
      reg spec ~enable:(do_push &: (wr_ptr ==:. k)) i.push_data)
  in
  { O.empty; full; level; head = mux rd_ptr entries }
;;
