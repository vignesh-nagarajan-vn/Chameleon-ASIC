(* generate.exe [rx|tx] < sheets > circuits.v: one module for every sheet *)

open! Core
open! Hardcaml
open Judge
module Rx = Circuit.With_interface (Receiver.I) (Receiver.O)
module Tx = Circuit.With_interface (Sender.I) (Sender.O)

let () =
  let want = List.tl_exn (Array.to_list (Sys.get_argv ())) in
  let want what = List.is_empty want || List.mem want what ~equal:String.equal in
  In_channel.iter_lines In_channel.stdin ~f:(fun line ->
    let sheet = Sheet.t_of_sexp (Sexp.of_string line) in
    if want "rx"
    then
      Rtl.print
        Verilog
        (Rx.create_exn ~name:("judge_rx_" ^ sheet.name) (Receiver.create sheet));
    if want "tx"
    then
      Rtl.print
        Verilog
        (Tx.create_exn ~name:("judge_tx_" ^ sheet.name) (Sender.create sheet)))
;;
