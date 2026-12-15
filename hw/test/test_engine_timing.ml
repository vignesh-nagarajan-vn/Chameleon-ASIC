(* Slots, start latency, the fractional divider and the timing contract
   (isa.md section 2, architecture.md sections 2 and 3). *)

open! Core
open Chameleon_hw
module H = Harness
module A = Asm

let%expect_test "start latency and slot ownership" =
  (* Each engine runs a NOP loop from its own entry point. *)
  let t = H.create () in
  for e = 0 to 3 do
    H.load t ~addr:(100 * e) [ A.jmp (100 * e) ];
    H.configure t ~engine:e { H.default_cfg with entry = 100 * e }
  done;
  let start_clock = t.clock in
  H.start t [ 0; 1; 2; 3 ];
  H.cycles t 24;
  printf "start command in clock %d\n" start_clock;
  for e = 0 to 3 do
    let issues = H.issues t ~engine:e |> List.map ~f:fst in
    printf
      "engine %d: first issue %d, issues %s\n"
      e
      (List.hd_exn issues)
      (List.map issues ~f:Int.to_string |> String.concat ~sep:" ")
  done;
  (* Start is applied in the first slot clock after the command, the engine
     loads its reset state there, and its first tick is 4 clocks later. *)
  [%expect
    {|
    start command in clock 20
    engine 0: first issue 28, issues 28 32 36 40 44
    engine 1: first issue 25, issues 25 29 33 37 41
    engine 2: first issue 26, issues 26 30 34 38 42
    engine 3: first issue 27, issues 27 31 35 39 43
    |}]
;;

(* Positions of the ticks of engine 0 among its slots, counted from the first
   slot after start. *)
let tick_slots ~div ~slots =
  let t = H.setup ~cfg:{ H.default_cfg with div } [ A.jmp 0 ] in
  let first_slot = (t.clock + 3) / 4 * 4 in
  H.cycles t ((4 * slots) + 4);
  H.events t ~engine:0
  |> List.map ~f:(fun e -> (e.clock - first_slot) / 4)
  |> List.filter ~f:(fun s -> s < slots)
;;

let%expect_test "fractional divider" =
  List.iter
    [ 0x100; 0x180; 0x200; 0x155; 0x0FF; 0; 0x340 ]
    ~f:(fun div ->
      let s = tick_slots ~div ~slots:16 in
      printf
        "DIV=0x%06x ticks at slots %s\n"
        div
        (List.map s ~f:Int.to_string |> String.concat ~sep:" "));
  (* 1.5 ticks in slots 0, 1, 3, 4, 6, 7 (isa.md section 2). DIV below 1.0
     counts as 1.0. Slot 0 is the start slot, which only loads the reset
     state, so the first tick is in slot 1. *)
  [%expect
    {|
    DIV=0x000100 ticks at slots 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15
    DIV=0x000180 ticks at slots 1 2 4 5 7 8 10 11 13 14
    DIV=0x000200 ticks at slots 1 3 5 7 9 11 13 15
    DIV=0x000155 ticks at slots 1 2 3 4 6 7 8 10 11 12 14 15
    DIV=0x0000ff ticks at slots 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15
    DIV=0x000000 ticks at slots 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15
    DIV=0x000340 ticks at slots 1 4 7 10 14
    |}]
;;

(* The timing contract: an instruction with delay d that does not stall
   retires, and the next one issues, exactly 1 + d ticks after its issue. *)
let%expect_test "timing contract: delay d takes 1 + d ticks" =
  List.iter [ 0x100; 0x180; 0x2A0 ] ~f:(fun div ->
    let delays = [ 0; 1; 2; 5; 31; 0; 3 ] in
    let prog = List.map delays ~f:(fun d -> A.nop ~delay:d ()) @ [ A.halt () ] in
    let t = H.run ~cfg:{ H.default_cfg with div } prog in
    let ev = H.events t ~engine:0 |> List.mapi ~f:(fun k e -> k, e) in
    let issue_ticks =
      List.filter_map ev ~f:(fun (k, e) -> if e.issue then Some (k, e.pc) else None)
    in
    let gaps =
      List.zip_exn (List.drop_last_exn issue_ticks) (List.tl_exn issue_ticks)
      |> List.map ~f:(fun ((k0, _), (k1, _)) -> k1 - k0)
    in
    printf
      "DIV=0x%x gaps in ticks: %s\n"
      div
      (List.map gaps ~f:Int.to_string |> String.concat ~sep:" ");
    List.iteri delays ~f:(fun k d ->
      if List.nth_exn gaps k <> 1 + d then raise_s [%message "contract" (k : int) (d : int)]));
  [%expect
    {|
    DIV=0x100 gaps in ticks: 1 2 3 6 32 1 4
    DIV=0x180 gaps in ticks: 1 2 3 6 32 1 4
    DIV=0x2a0 gaps in ticks: 1 2 3 6 32 1 4
    |}]
;;

let%expect_test "every tick retires exactly one instruction when nothing stalls" =
  (* With DIV = 1.0 and no delays, one instruction issues and retires on every
     slot of the engine. *)
  let t = H.run [ A.set_x 3; A.jmp ~cond:Isa.cond_x_dec 1; A.halt () ] in
  List.iter (H.events t ~engine:0) ~f:(fun e ->
    printf "clock %d pc %d issue %b retire %b\n" e.clock e.pc e.issue e.retire);
  H.print_regs t 0;
  [%expect
    {|
    clock 12 pc 0 issue true retire true
    clock 16 pc 1 issue true retire true
    clock 20 pc 1 issue true retire true
    clock 24 pc 1 issue true retire true
    clock 28 pc 1 issue true retire true
    clock 32 pc 2 issue true retire true
    HALTED pc=2 x=ffff y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "pin writes reach the block output one clock after the slot" =
  let t =
    H.run [ A.set_pins ~mask:0xFF 0xA5; A.set_pins ~mask:0x0F 0x03 ~delay:1; A.halt () ]
  in
  let issues = H.issues t ~engine:0 in
  List.iter issues ~f:(fun (c, pc) -> printf "issue pc %d at clock %d\n" pc c);
  let first = fst (List.hd_exn issues) in
  let hist = H.pin_history t ~engine:0 ~from:first ~until:(first + 6) in
  printf "pins from clock %d: %s\n" first
    (List.map hist ~f:(sprintf "%02x") |> String.concat ~sep:" ");
  [%expect
    {|
    issue pc 0 at clock 12
    issue pc 1 at clock 16
    issue pc 2 at clock 24
    pins from clock 12: 00 a5 a5 a5 a5 a3
    |}]
;;
