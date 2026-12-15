open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Uart_tx.I) (Uart_tx.O)

(* Runs one frame and returns the tx level for every cycle, starting the cycle
   after [start] is sampled. *)
let run_frame ?(cycles_after = 4) ~divisor data =
  let sim = Sim.create Uart_tx.create in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  i.clear := Bits.vdd;
  Cyclesim.cycle sim;
  i.clear := Bits.gnd;
  i.divisor := Bits.of_int ~width:16 divisor;
  i.data := Bits.of_int ~width:8 data;
  i.start := Bits.vdd;
  Cyclesim.cycle sim;
  i.start := Bits.gnd;
  (* An explicit loop: Base's List.init does not promise to call [f] in order,
     and each sample advances the simulation. *)
  let samples = ref [] in
  for _ = 1 to (10 * divisor) + cycles_after do
    samples := (Bits.to_int !(o.tx), Bits.to_int !(o.busy)) :: !samples;
    Cyclesim.cycle sim
  done;
  List.rev !samples
;;

(* Decodes a frame by sampling the middle of each bit, as a receiver would. *)
let decode ~divisor levels =
  let sample k = List.nth_exn levels ((k * divisor) + (divisor / 2)) in
  let start = sample 0 and stop = sample 9 in
  let data =
    List.init 8 ~f:(fun b -> sample (b + 1) lsl b) |> List.fold ~init:0 ~f:( lor )
  in
  start, data, stop
;;

let%expect_test "frame for 0xA5 at 4 cycles per bit" =
  let levels = run_frame ~divisor:4 0xA5 in
  let tx = List.map levels ~f:fst and busy = List.map levels ~f:snd in
  let show l = List.map l ~f:Int.to_string |> String.concat in
  print_endline ("tx   " ^ show tx);
  print_endline ("busy " ^ show busy);
  let start, data, stop = decode ~divisor:4 tx in
  printf "start=%d data=0x%02X stop=%d\n" start data stop;
  [%expect {|
    tx   00001111000011110000000011110000111111111111
    busy 11111111111111111111111111111111111111110000
    start=0 data=0xA5 stop=1
    |}]
;;

let%expect_test "every byte round-trips at several divisors" =
  List.iter [ 2; 3; 7; 521 ] ~f:(fun divisor ->
    for data = 0 to 255 do
      let cycles = run_frame ~cycles_after:1 ~divisor data in
      let start, got, stop = decode ~divisor (List.map cycles ~f:fst) in
      if start <> 0 || stop <> 1 || got <> data
      then raise_s [%message "bad frame" (divisor : int) (data : int) (got : int)];
      (* Exactly 10 bit times: busy through the stop bit, idle right after. *)
      let last_busy = List.nth_exn cycles ((10 * divisor) - 1)
      and after = List.nth_exn cycles (10 * divisor) in
      if not ([%equal: int * int] last_busy (1, 1) && [%equal: int * int] after (1, 0))
      then raise_s [%message "bad frame length" (divisor : int) (data : int)]
    done);
  print_endline "ok";
  [%expect {| ok |}]
;;
