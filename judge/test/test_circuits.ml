(* The circuits in the Hardcaml simulator. *)

open! Core
open! Hardcaml
open Judge
module Bench = Judge_sim.Bench
module Waveform = Hardcaml_waveterm_cyclesim.Waveform
module Rule = Hardcaml_waveterm_kernel.Display_rule

let rng () = Random.State.make [| 1 |]
let name = Rule.port_name_is
let bit = Rule.port_name_is ~wave_format:Bit

(* The sender of the small Manchester protocol, one clock a chip: the head 11100011,
   then 01 for a 0 and 10 for a 1. *)
let%expect_test "a frame of the small protocol, from the sender circuit" =
  let module Tx = Cyclesim.With_interface (Sender.I) (Sender.O) in
  let waves, sim = Waveform.create (Tx.create (Sender.create Example.small)) in
  let i = Cyclesim.inputs sim in
  let index = (Cyclesim.outputs ~clock_edge:After sim).index in
  i.clear := Bits.vdd;
  Cyclesim.cycle sim;
  i.clear := Bits.gnd;
  for _ = 1 to 20 do
    Cyclesim.cycle sim
  done;
  i.start := Bits.vdd;
  i.units := Bits.of_int ~width:6 2;
  Cyclesim.cycle sim;
  i.start := Bits.gnd;
  for _ = 1 to 44 do
    i.word := Bits.of_int ~width:16 (if Bits.to_int !index = 0 then 0x9 else 0x6);
    Cyclesim.cycle sim
  done;
  Waveform.print
    waves
    ~start_cycle:20
    ~wave_width:0
    ~display_width:120
    ~display_height:18
    ~display_rules:
      [ bit "clock"
      ; bit "start"
      ; name "index" ~wave_format:Unsigned_int
      ; name "word" ~wave_format:Hex
      ; bit "line"
      ];
  [%expect {|
    ┌Signals───────────┐┌Waves─────────────────────────────────────────────────────────────────────────────────────────────┐
    │clock             ││┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐┌┐│
    │                  ││ └┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└┘└│
    │start             ││  ┌─┐                                                                                             │
    │                  ││──┘ └───────────────────────────────────────────────────────────────────────────────────────      │
    │                  ││──────────────────────────────────────────────────┬───────────────┬─────────────────────────      │
    │index             ││ 0                                                │1              │2                              │
    │                  ││──────────────────────────────────────────────────┴───────────────┴─────────────────────────      │
    │                  ││────┬─────────────────────────────────────────────┬─────────────────────────────────────────      │
    │word              ││ 00.│0009                                         │0006                                           │
    │                  ││────┴─────────────────────────────────────────────┴─────────────────────────────────────────      │
    │line              ││      ┌─────┐     ┌───┐ ┌─┐ ┌───┐   ┌───┐   ┌─┐ ┌───┐   ┌───┐ ┌─┐   ┌───┐ ┌─┐   ┌─┐ ┌─┐           │
    │                  ││──────┘     └─────┘   └─┘ └─┘   └───┘   └───┘ └─┘   └───┘   └─┘ └───┘   └─┘ └───┘ └─┘ └─────      │
    │                  ││                                                                                                  │
    │                  ││                                                                                                  │
    │                  ││                                                                                                  │
    │                  ││                                                                                                  │
    └──────────────────┘└──────────────────────────────────────────────────────────────────────────────────────────────────┘
    |}]
;;

(* The same frame read by the receiver circuit: 16 clocks a chip. A character of the
   picture is half a chip. *)
let%expect_test "the receiver circuit reads it" =
  let module Rx = Cyclesim.With_interface (Receiver.I) (Receiver.O) in
  let waves, sim = Waveform.create (Rx.create (Receiver.create Example.small)) in
  let i = Cyclesim.inputs sim in
  let chips = Definition.chips Example.small ~users:[] ~payload:[ 9; 6 ] in
  i.clear := Bits.vdd;
  Cyclesim.cycle sim;
  i.clear := Bits.gnd;
  String.iter (String.make 14 '0' ^ chips ^ "0000") ~f:(fun c ->
    i.line := Bits.of_bool (Char.equal c '1');
    for _ = 1 to 16 do
      Cyclesim.cycle sim
    done);
  Waveform.print
    waves
    ~start_cycle:(13 * 16)
    ~wave_width:(-8)
    ~display_width:112
    ~display_height:20
    ~display_rules:
      [ bit "line"
      ; bit "busy"
      ; name "units" ~wave_format:Unsigned_int
      ; name "value" ~wave_format:Hex
      ; bit "frame"
      ; bit "ok"
      ];
  [%expect {|
    ┌Signals───────────┐┌Waves─────────────────────────────────────────────────────────────────────────────────────┐
    │line              ││  ╥─────╥     ╥───╥ ╥─╥ ╥───╥   ╥───╥   ╥─╥ ╥───╥   ╥───╥ ╥─╥   ╥───╥ ╥─╥   ╥─╥ ╥─╥       │
    │                  ││──╨     ╨─────╨   ╨─╨ ╨─╨   ╨───╨   ╨───╨ ╨─╨   ╨───╨   ╨─╨ ╨───╨   ╨─╨ ╨───╨ ╨─╨ ╨───────│
    │busy              ││                 ╥───────────────────────────────────────────────────────────────╥        │
    │                  ││─────────────────╨                                                               ╨────────│
    │                  ││─────────────────────────────────╥────────────────────────────────────────────────────────│
    │units             ││ 0                               ║ 2                                                      │
    │                  ││─────────────────────────────────╨────────────────────────────────────────────────────────│
    │                  ││─────────────────────────────────────────────────╥───────────────╥────────────────────────│
    │value             ││ 0000                                            ║ 0009          ║ 0006                   │
    │                  ││─────────────────────────────────────────────────╨───────────────╨────────────────────────│
    │frame             ││                                                                                 ╥        │
    │                  ││─────────────────────────────────────────────────────────────────────────────────╨────────│
    │ok                ││                                                                                 ╥        │
    │                  ││─────────────────────────────────────────────────────────────────────────────────╨────────│
    │                  ││                                                                                          │
    │                  ││                                                                                          │
    │                  ││                                                                                          │
    │                  ││                                                                                          │
    └──────────────────┘└──────────────────────────────────────────────────────────────────────────────────────────┘
    |}];
  print_s
    [%sexp
      (Bench.receive (rng ()) Example.small (Bench.idle Example.small 20 ^ chips ^ "0000")
       : Bench.Frame.t list)];
  [%expect {| (((values (9 6)) (ok true) (errors ()))) |}]
;;

(* What is wrong is named *)
let%expect_test "errors" =
  let show (sheet : Sheet.t) line =
    let line = Bench.idle sheet 20 ^ line ^ Bench.idle sheet 20 in
    print_s [%sexp (Bench.receive (rng ()) sheet line : Bench.Frame.t list)]
  in
  let flip at s =
    String.mapi s ~f:(fun i c ->
      if List.mem at i ~equal:Int.equal then if Char.equal c '1' then '0' else '1' else c)
  in
  let small = Definition.chips Example.small ~users:[] ~payload:[ 9; 6 ] in
  let uart = Definition.chips Example.uart ~users:[] ~payload:[ 0x41; 0x07 ] in
  let usb = Definition.chips Example.usb ~users:[] ~payload:[ 0xff; 0x01 ] in
  print_endline "a bit of the payload the other way round";
  show Example.small (flip [ 16; 17 ] small);
  print_endline "one chip of the payload";
  show Example.small (flip [ 17 ] small);
  print_endline "a length of 10";
  show Example.small (flip [ 8; 9 ] small);
  print_endline "a parity bit, a stop bit";
  show Example.uart (flip [ 20 ] uart);
  show Example.uart (flip [ 21 ] uart);
  print_endline "a stuffed bit in its place, and none";
  show Example.usb usb;
  show Example.usb (String.prefix usb 13 ^ flip (List.range 0 12) (String.drop_prefix usb 13));
  [%expect {|
    a bit of the payload the other way round
    (((values (1 6)) (ok false) (errors (check))))
    one chip of the payload
    (((values ()) (ok false) (errors (symbol))))
    a length of 10
    (((values ()) (ok false) (errors (length))))
    a parity bit, a stop bit
    (((values (65 7)) (ok false) (errors (around))))
    (((values (65 7)) (ok false) (errors (around))))
    a stuffed bit in its place, and none
    (((values (255 1)) (ok true) (errors ())))
    (((values ()) (ok false) (errors (stuffing))))
    |}]
;;

(* Two frames with nothing but the gap between them, on a line that begins in the middle
   of a frame. *)
let%expect_test "a receiver that wakes up in the middle of a frame" =
  let one payload = Definition.chips Example.small ~users:[] ~payload in
  let gap = Bench.idle Example.small Example.small.gap in
  let line =
    String.drop_prefix (one [ 1; 2; 3; 4 ]) 11 ^ gap ^ one [ 5 ] ^ gap ^ one [ 6; 7 ] ^ gap
  in
  print_s [%sexp (Bench.receive (rng ()) Example.small line : Bench.Frame.t list)];
  [%expect {| (((values (5)) (ok true) (errors ())) ((values (6 7)) (ok true) (errors ()))) |}]
;;

(* Both circuits against the definition, for the sheets of the file. The whole run over
   1,000 sheets is bin/selfcheck.exe *)
let%expect_test "a slow and a fast clock, moved edges" =
  List.iter [ Example.uart; Example.small; Example.usb ] ~f:(fun sheet ->
    List.iter [ 0., 0.; 0.02, 0.1; -0.02, 0.1; 0.10, 0. ] ~f:(fun (drift, jitter) ->
      let rng = rng () in
      let good =
        List.count (List.range 0 50) ~f:(fun _ ->
          let tx, rx, _ = Bench.check_frame ~drift ~jitter rng sheet in
          tx && rx)
      in
      printf "%-6s clock %+.0f%%, edges %.1f chips: %d of 50\n" sheet.name (drift *. 100.) jitter good));
  [%expect {|
    uart   clock +0%, edges 0.0 chips: 50 of 50
    uart   clock +2%, edges 0.1 chips: 50 of 50
    uart   clock -2%, edges 0.1 chips: 50 of 50
    uart   clock +10%, edges 0.0 chips: 43 of 50
    small  clock +0%, edges 0.0 chips: 50 of 50
    small  clock +2%, edges 0.1 chips: 50 of 50
    small  clock -2%, edges 0.1 chips: 50 of 50
    small  clock +10%, edges 0.0 chips: 50 of 50
    usb    clock +0%, edges 0.0 chips: 50 of 50
    usb    clock +2%, edges 0.1 chips: 50 of 50
    usb    clock -2%, edges 0.1 chips: 50 of 50
    usb    clock +10%, edges 0.0 chips: 44 of 50
    |}]
;;

(* A receiver that gives a frame up in the middle of a unit has to forget the parity of
   that unit. It did not at first: the comparison with the first judge showed it
   (README.md, "Where the judges differed"). *)
let%expect_test "a good frame right behind one that was given up" =
  let sheet =
    { Example.uart with
      name = "parity"
    ; code = Example.small.code
    ; wrap = Some { before = ""; after = ""; parity = Some Even }
    }
  in
  let good = Definition.chips sheet ~users:[] ~payload:[ 0x41; 0x07 ] in
  let gap = Bench.idle sheet sheet.gap in
  (* The second bit of the payload is no symbol. The first, a 1, is already counted. *)
  let broken =
    String.mapi good ~f:(fun i c -> if i = String.length sheet.head + 3 then good.[i - 1] else c)
  in
  print_s [%sexp (Bench.receive (rng ()) sheet (gap ^ broken ^ gap ^ good ^ gap) : Bench.Frame.t list)];
  [%expect {|
    (((values ()) (ok false) (errors (symbol)))
     ((values (65 7)) (ok true) (errors ())))
    |}]
;;
