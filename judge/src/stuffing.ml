(* The count of equal bits, the same in both directions. [due]: the next bit on the
   wire is a stuffed one. *)

open! Core
open! Hardcaml
open! Signal

type t =
  { due : Signal.t
  ; last_bit : Signal.t
  ; due_next : Signal.t (* after the bit that is on the wire now *)
  }

let none = { due = gnd; last_bit = gnd; due_next = gnd }

let create (sheet : Sheet.t) spec ~start ~valid ~bit =
  match sheet.stuff with
  | None -> none
  | Some { n; kind } ->
    let width = num_bits_to_represent n in
    let same = wire width
    and last_bit = wire 1
    and due = wire 1 in
    let count =
      mux2 (bit ==: last_bit) (mux2 (same ==:. n) same (same +:. 1)) (of_int ~width 1)
    in
    let counted =
      match kind with
      | Both -> vdd
      | Ones -> bit
      | Zeros -> ~:bit
    in
    let due_next = count ==:. n &: counted &: ~:(bit ==: last_bit &: (same ==:. n)) in
    let keep now next first = mux2 start first (mux2 valid next now) in
    same <== reg spec (keep same count (of_int ~width 1));
    last_bit <== reg spec (keep last_bit bit (of_int ~width:1 (Sheet.head_bit sheet)));
    due <== reg spec (keep due due_next gnd);
    { due; last_bit; due_next }
;;
