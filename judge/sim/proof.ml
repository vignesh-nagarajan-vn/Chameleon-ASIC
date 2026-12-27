(* Proofs with hardcaml_verify and a SAT solver (minisat). *)

open! Core
open! Hardcaml
open Judge
module Gates = Hardcaml_verify.Comb_gates
module Solver = Hardcaml_verify.Solver

let holds property =
  match Solver.solve ~solver:Solver.minisat (Gates.cnf Gates.(~:property)) with
  | Ok Unsat -> true
  | Ok (Sat _) -> false
  | Error e -> Error.raise e
;;

(* The definition is long division, so it is linear: the remainder of a message is the
   XOR of the remainders of its bits. [bits] input bits after the register [state]. *)
let by_definition ~width ~poly state input =
  let n = Gates.width input in
  let term bit value =
    Gates.( &: ) (Gates.repeat bit width) (Gates.of_int ~width value)
  in
  let zeros = List.init n ~f:(fun _ -> 0) in
  let from_state =
    List.mapi (Gates.bits_lsb state) ~f:(fun j bit ->
      term bit (Definition.crc ~width ~poly ~init:(1 lsl j) zeros))
  and from_input =
    List.mapi (Gates.bits_msb input) ~f:(fun j bit ->
      term
        bit
        (Definition.crc ~width ~poly ~init:0 (List.init n ~f:(fun i -> Bool.to_int (i = j)))))
  in
  List.reduce_exn (from_state @ from_input) ~f:Gates.( ^: )
;;

(* For every state of the register and every input: the circuit is the definition. *)
let crc_is_right ?(planted = 0) ~width ~poly bits =
  let state = Gates.input "state" width
  and input = Gates.input "input" bits in
  let circuit = Parts.crc_step (module Gates) ~poly:(poly lxor planted) state input in
  let definition = by_definition ~width ~poly state input in
  holds Gates.(circuit ==: definition)
;;
