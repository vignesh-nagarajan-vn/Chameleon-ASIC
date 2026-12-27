(* Proofs with hardcaml_verify and a SAT solver. *)

open! Core
open! Hardcaml
open Judge
module Gates = Hardcaml_verify.Comb_gates
open Judge_sim.Proof

(* One polynomial for each width, from the constants of SHA-256, and four step sizes of
   the line codes. bin/prove.exe does it for every CRC that was drawn. *)
let%expect_test "the CRC circuit is long division" =
  let widths = List.range 4 33 in
  let poly w = (0x428a2f98 lxor (0x71374491 * w)) land ((1 lsl w) - 1) lor 1 in
  let proved =
    List.count widths ~f:(fun width ->
      List.for_all [ 1; 2; 3; 4 ] ~f:(crc_is_right ~width ~poly:(poly width)))
  in
  let caught =
    List.count widths ~f:(fun width ->
      not (crc_is_right ~planted:(1 lsl (width / 2)) ~width ~poly:(poly width) 4))
  in
  printf "%d widths: %d proved, %d planted faults found\n" (List.length widths) proved caught;
  [%expect {| 29 widths: 29 proved, 29 planted faults found |}]
;;

(* The whitening register of the sheet p is the same register without input: k steps give
   the first k bits of the keystream of the definition, for a few seeds by simulation and
   for every state by proof that one step after the other is k steps at once. *)
let%expect_test "k steps of the LFSR are k single steps" =
  let good =
    List.count (List.range 5 17) ~f:(fun width ->
      let poly = 0x1235 land ((1 lsl width) - 1) lor 1 in
      let state = Gates.input "state" width in
      let out, next = Parts.lfsr_steps (module Gates) Galois_left ~poly ~k:4 state in
      let without_input = Parts.crc_step (module Gates) ~poly state (Gates.zero 4) in
      (* the bits that go out are the quotient: by the definition of the first bits *)
      let stream seed = Definition.keystream { width; poly; seed } 4 in
      let quotient =
        List.mapi (Gates.bits_lsb state) ~f:(fun j bit ->
          let bits = List.map (stream (1 lsl j)) ~f:(fun b -> Gates.of_int ~width:1 b) in
          Gates.( &: ) (Gates.repeat bit 4) (Gates.concat_msb bits))
        |> List.reduce_exn ~f:Gates.( ^: )
      in
      holds Gates.(next ==: without_input &: (out ==: quotient)))
  in
  printf "%d of 12 widths proved\n" good;
  [%expect {| 12 of 12 widths proved |}]
;;
