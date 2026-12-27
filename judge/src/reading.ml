(* The questions of judge/README.md that the text of a data sheet leaves open, with
   the answers that were given before the first judge was opened. *)

open! Core

module Lfsr_form = struct
  (* [Galois_left] is the CRC register without input. [Fibonacci_right] gives out the
     lowest bit, and the parity of the bits under the polynomial comes in at the top.
     [Fibonacci_left] is its mirror image. *)
  type t =
    | Galois_left
    | Galois_right
    | Fibonacci_left
    | Fibonacci_right
  [@@deriving sexp, equal, enumerate]
end

type t =
  { idle_before_mark : int (* Q1: chips of idle line, on top of the longest run *)
  ; stuff_at_end : bool (* Q2 *)
  ; parity_covers_wrap : bool (* Q3 *)
  ; fold_long_units : bool (* Q5 *)
  ; lfsr : Lfsr_form.t (* Q6 *)
  ; check_whitened : bool (* Q7 *)
  ; parity_whitened : bool (* Q8 *)
  }
[@@deriving sexp, equal]

let first =
  { idle_before_mark = 2
  ; stuff_at_end = true
  ; parity_covers_wrap = false
  ; fold_long_units = false
  ; lfsr = Galois_left
  ; check_whitened = false
  ; parity_whitened = true
  }
;;
