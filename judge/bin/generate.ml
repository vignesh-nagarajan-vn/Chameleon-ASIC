(* generate.exe < sheets > circuits.v           a receiver and a sender for every sheet
   generate.exe faults KEY < sheets > circuits.v    from sheets with one wrong detail. What
                                                it is goes to stderr
   generate.exe rx|tx NAME < sheets             one circuit, for a look *)

open! Core
open! Hardcaml
open Judge
module Rx = Circuit.With_interface (Receiver.I) (Receiver.O)
module Tx = Circuit.With_interface (Sender.I) (Sender.O)

let receiver (sheet : Sheet.t) =
  Rtl.print Verilog (Rx.create_exn ~name:("judge_rx_" ^ sheet.name) (Receiver.create sheet))
;;

let sender (sheet : Sheet.t) =
  Rtl.print Verilog (Tx.create_exn ~name:("judge_tx_" ^ sheet.name) (Sender.create sheet))
;;

let () =
  let sheets =
    In_channel.input_lines In_channel.stdin
    |> List.map ~f:(fun line -> Sheet.t_of_sexp (Sexp.of_string line))
  in
  let one name = List.find_exn sheets ~f:(fun s -> String.equal s.name name) in
  match List.tl_exn (Array.to_list (Sys.get_argv ())) with
  | [] ->
    List.iter sheets ~f:(fun sheet ->
      receiver sheet;
      sender sheet)
  | [ "faults"; key ] ->
    List.iter sheets ~f:(fun sheet ->
      let rng = Random.State.make [| String.hash (key ^ sheet.name) |] in
      let fault, wrong = Fault.random rng sheet in
      eprintf "%s %s\n" sheet.name (Sexp.to_string [%sexp (fault : Fault.t)]);
      receiver wrong;
      sender wrong)
  | [ "rx"; name ] -> receiver (one name)
  | [ "tx"; name ] -> sender (one name)
  | _ -> failwith "generate.exe [faults KEY | rx NAME | tx NAME] < sheets"
;;
