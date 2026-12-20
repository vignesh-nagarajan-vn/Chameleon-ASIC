(* Pin crossbar. Expected values worked out by hand from architecture.md 5 and
   5.1 and host-interface.md 3.4. *)

open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Crossbar.I) (Crossbar.O)

type t =
  { sim : (Bits.t ref Crossbar.I.t, Bits.t ref Crossbar.O.t) Cyclesim.t
  ; i : Bits.t ref Crossbar.I.t
  ; o : Bits.t ref Crossbar.O.t
  }

let set r v = r := Bits.of_int ~width:(Bits.width !r) v
let get r = Bits.to_int !r
let cycle t = Cyclesim.cycle t.sim

let create () =
  let sim = Sim.create Crossbar.create in
  let t = { sim; i = Cyclesim.inputs sim; o = Cyclesim.outputs ~clock_edge:Before sim } in
  set t.i.clear 1;
  Cyclesim.reset sim;
  set t.i.clear 0;
  t
;;

let write t k v =
  set t.i.we 1;
  set t.i.addr k;
  set t.i.wdata v;
  cycle t;
  set t.i.we 0
;;

let read t k =
  set t.i.addr k;
  cycle t;
  get t.o.rdata
;;

let engine_pins t e ~out ~oe =
  set (List.nth_exn t.i.pins_out e) out;
  set (List.nth_exn t.i.pins_oe e) oe
;;

(* Two cycles: the output register, then the cycle that shows it. *)
let show t =
  cycle t;
  cycle t;
  printf "uo=%02x uio_out=%02x uio_oe=%02x\n" (get t.o.uo) (get t.o.uio_out) (get t.o.uio_oe)
;;

let xb ?(od = 0) ?(inv = 0) ~src ~oe_src () =
  src lor (oe_src lsl 8) lor (od lsl 16) lor (inv lsl 17)
;;

let%expect_test "reset map and register readback" =
  let t = create () in
  List.iter [ 0; 5; 6; 8; 15; 0x10; 0x13; 0x14; 0x18; 0x19; 0x1f ] ~f:(fun k ->
    printf "%02x: %08x\n" k (read t k));
  engine_pins t 0 ~out:0xFF ~oe:0;
  show t;
  engine_pins t 1 ~out:0xA5 ~oe:0x3C;
  engine_pins t 2 ~out:0xFF ~oe:0xFF;
  show t;
  (* Unused bits read 0. *)
  List.iter [ 0; 8; 0x10; 0x18; 0x19 ] ~f:(fun k ->
    write t k 0xFFFF_FFFF;
    printf "%02x: %08x\n" k (read t k));
  [%expect {|
    00: 00000000
    05: 00000005
    06: 00000000
    08: 00000808
    0f: 00000f0f
    10: 76543210
    13: 76543210
    14: 0000ffff
    18: 00000000
    19: 00000000
    1f: 00000000
    uo=3f uio_out=00 uio_oe=00
    uo=3f uio_out=a5 uio_oe=3c
    00: 0002003f
    08: 00033f3f
    10: ffffffff
    18: 00007fff
    19: 00ffffff
    |}]
;;

let%expect_test "every source code reaches a plain output and an output enable" =
  let t = create () in
  (* One source at a time is 1; the codes that see it must be exactly its own
     (and 63, constant 1). *)
  let seen () =
    List.filter (List.init 64 ~f:Fn.id) ~f:(fun code ->
      write t 3 code;
      write t 0x0A (xb ~src:62 ~oe_src:code ());
      for _ = 1 to 5 do
        cycle t
      done;
      let v = (get t.o.uo lsr 3) land 1 in
      let e = (get t.o.uio_oe lsr 2) land 1 in
      (* Value and enable are driven alike below, so both must agree. *)
      if v <> e then printf "code %d: value %d enable %d\n" code v e;
      v = 1)
  in
  let check name expected =
    let got = seen () in
    if not ([%equal: int list] got (expected @ [ 63 ]))
    then print_s [%message "MISMATCH" name (got : int list)]
  in
  check "none" [];
  for e = 0 to 3 do
    for k = 0 to 7 do
      engine_pins t e ~out:(1 lsl k) ~oe:(1 lsl k);
      check "engine" [ (8 * e) + k ]
    done;
    engine_pins t e ~out:0 ~oe:0
  done;
  for l = 0 to 3 do
    set t.i.lane_value (1 lsl l);
    set t.i.lane_oe (1 lsl l);
    check "lane" [ 32 + l ]
  done;
  set t.i.lane_value 0;
  set t.i.lane_oe 0;
  for p = 0 to 12 do
    set t.i.pads (1 lsl p);
    check "passthrough" [ 40 + p ]
  done;
  print_endline "done";
  [%expect {| done |}]
;;

let%expect_test "engine oe_src selects the output enable, not the value" =
  let t = create () in
  write t 8 (xb ~src:20 ~oe_src:20 ());
  engine_pins t 2 ~out:0x10 ~oe:0;
  show t;
  engine_pins t 2 ~out:0 ~oe:0x10;
  show t;
  [%expect {|
    uo=00 uio_out=01 uio_oe=00
    uo=00 uio_out=00 uio_oe=01
    |}]
;;

let%expect_test "open drain and inversion on uio[0]" =
  let t = create () in
  List.iter [ 0, 0; 0, 1; 1, 0; 1, 1 ] ~f:(fun (od, inv) ->
    write t 8 (xb ~src:0 ~oe_src:63 ~od ~inv ());
    List.iter [ 0; 1 ] ~f:(fun v ->
      engine_pins t 0 ~out:v ~oe:0;
      printf "od=%d inv=%d source=%d: " od inv v;
      show t));
  print_endline "open drain with the output enable off:";
  write t 8 (xb ~src:62 ~oe_src:62 ~od:1 ());
  show t;
  [%expect {|
    od=0 inv=0 source=0: uo=00 uio_out=00 uio_oe=01
    od=0 inv=0 source=1: uo=01 uio_out=01 uio_oe=01
    od=0 inv=1 source=0: uo=00 uio_out=01 uio_oe=01
    od=0 inv=1 source=1: uo=01 uio_out=00 uio_oe=01
    od=1 inv=0 source=0: uo=00 uio_out=00 uio_oe=01
    od=1 inv=0 source=1: uo=01 uio_out=00 uio_oe=00
    od=1 inv=1 source=0: uo=00 uio_out=00 uio_oe=00
    od=1 inv=1 source=1: uo=01 uio_out=00 uio_oe=01
    open drain with the output enable off:
    uo=01 uio_out=00 uio_oe=00
    |}]
;;

(* Clocks from a pad change to the first clock in which [f] holds. *)
let latency t f =
  let rec go n = if n > 20 then -1 else (cycle t; if f () then n else go (n + 1)) in
  go 0
;;

let%expect_test "latency, with and without the filter" =
  List.iter [ 0; 1; 2; 3; 4; 5; 7 ] ~f:(fun code ->
    let t = create () in
    write t 0x18 (code lsl 6);
    write t 0 (40 + 2);
    for _ = 1 to 5 do cycle t done;
    let engine () = (get (List.nth_exn t.o.pins_in 3) lsr 2) land 1 in
    set t.i.pads 4;
    let rise = latency t (fun () -> engine () = 1) in
    for _ = 1 to 12 do cycle t done;
    set t.i.pads 0;
    let fall = latency t (fun () -> engine () = 0) in
    for _ = 1 to 12 do cycle t done;
    set t.i.pads 4;
    let pass = latency t (fun () -> get t.o.uo land 1 = 1) in
    printf "code %d: engine rise %d fall %d, passthrough %d\n" code rise fall pass);
  (* Engine pin to pad: one register after the engine's own. *)
  let t = create () in
  engine_pins t 0 ~out:1 ~oe:0;
  printf "engine to pad %d\n" (latency t (fun () -> get t.o.uo land 1 = 1));
  [%expect {|
    code 0: engine rise 3 fall 3, passthrough 3
    code 1: engine rise 4 fall 4, passthrough 4
    code 2: engine rise 5 fall 5, passthrough 5
    code 3: engine rise 7 fall 7, passthrough 7
    code 4: engine rise 11 fall 11, passthrough 11
    code 5: engine rise 3 fall 3, passthrough 3
    code 7: engine rise 3 fall 3, passthrough 3
    engine to pad 1
    |}]
;;

let%expect_test "filter drops pulses shorter than N clocks" =
  List.iter [ 1, 1; 2, 2; 3, 4; 4, 8 ] ~f:(fun (code, n) ->
    let passes ~level ~width =
      let t = create () in
      write t 0x19 (code lsl 21);
      write t 0x10 0xC;
      let idle = if level = 1 then 0 else 1 lsl 12 in
      set t.i.pads idle;
      for _ = 1 to 20 do cycle t done;
      set t.i.pads (idle lxor (1 lsl 12));
      for _ = 1 to width do cycle t done;
      set t.i.pads idle;
      let seen = ref 0 in
      for _ = 1 to 24 do
        cycle t;
        if get (List.hd_exn t.o.pins_in) land 1 = level then incr seen
      done;
      !seen
    in
    List.iter [ 1; 0 ] ~f:(fun level ->
      printf "N=%d level %d:" n level;
      List.iter [ n - 1; n; n + 3 ] ~f:(fun width ->
        if width > 0 then printf " %d->%d" width (passes ~level ~width));
      print_endline ""));
  [%expect {|
    N=1 level 1: 1->1 4->4
    N=1 level 0: 1->1 4->4
    N=2 level 1: 1->0 2->2 5->5
    N=2 level 0: 1->0 2->2 5->5
    N=4 level 1: 3->0 4->4 7->7
    N=4 level 0: 3->0 4->4 7->7
    N=8 level 1: 7->0 8->8 11->11
    N=8 level 0: 7->0 8->8 11->11
    |}]
;;

let%expect_test "input selects" =
  let t = create () in
  (* Engine 2 inputs 0 to 7 take pins 12, 11, 10, 9, 0, 13, 14, 15. *)
  write t 0x12 0xFED0_9ABC;
  let all () =
    for _ = 1 to 4 do cycle t done;
    print_endline
      (String.concat ~sep:" " (List.map t.o.pins_in ~f:(fun p -> sprintf "%02x" (get p))))
  in
  set t.i.pads 0x1FFF;
  all ();
  set t.i.pads 0x1001;
  all ();
  set t.i.pads 0x00E0;
  all ();
  [%expect {|
    ff ff 1f ff
    01 01 11 01
    e0 e0 00 e0
    |}]
;;
