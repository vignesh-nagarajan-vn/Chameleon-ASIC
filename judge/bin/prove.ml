(* prove.exe < sheets: for every CRC in the sheets, the circuit that takes the bits of a
   symbol is long division, for every state of the register and every input. *)

open! Core
open Judge

let () =
  let proved = ref 0
  and wrong = ref 0
  and widths = Int.Hash_set.create () in
  In_channel.iter_lines In_channel.stdin ~f:(fun line ->
    let sheet = Sheet.t_of_sexp (Sexp.of_string line) in
    List.iter sheet.fields ~f:(fun f ->
      match f.kind with
      | Check { sum = Crc { poly }; _ } ->
        if Judge_sim.Proof.crc_is_right ~width:f.bits ~poly sheet.code.bits
        then (
          incr proved;
          Hash_set.add widths f.bits)
        else (
          incr wrong;
          printf "%s: the CRC circuit is wrong\n" sheet.name)
      | _ -> ()));
  printf "%d CRC circuits of %d widths proved, %d wrong\n" !proved (Hash_set.length widths) !wrong;
  if !wrong > 0 then exit 1
;;
