(* Host commands and FIFO races: rulings R14 to R18 (isa.md section 8,
   architecture.md section 3.1). Expected values worked out by hand. *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

let ticks_str t ~from =
  H.events t ~engine:0
  |> List.filter ~f:(fun e -> e.clock >= from)
  |> List.map ~f:(fun e ->
    sprintf "%d@%d:%c%c" e.pc e.clock (if e.issue then 'i' else '-') (if e.retire then 'r' else '-'))
  |> String.concat ~sep:" "
;;

(* First issue clock of engine 0 after a start pulsed in clock [s]. *)
let first_issue_after s = ((s + 4) / 4 * 4) + 4

(* Runs [n] clocks; [f t] runs before each one. *)
let drive t n ~f =
  for _ = 1 to n do
    f t;
    H.cycle t
  done
;;

let at t clock r mask = H.set r (if t.H.clock = clock then mask else 0)

let%expect_test "R17: start keeps pin values and output enables" =
  let t = H.create () in
  H.load t [ A.set_pins ~mask:1 1; A.set_pindirs ~mask:1 1; A.halt () ];
  H.load t ~addr:10 [ A.nop ~delay:2 (); A.set_pins ~mask:1 0; A.halt () ];
  H.configure t ~engine:0 H.default_cfg;
  H.start t [ 0 ];
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:100;
  H.print_regs t 0;
  H.pulse t t.i.stop 1;
  H.cycles t 4;
  H.configure t ~engine:0 { H.default_cfg with entry = 10 };
  let s = t.clock in
  H.start t [ 0 ];
  let slot = first_issue_after s - 4 in
  (* Just after the start slot: RUNNING at ENTRY, pins untouched *)
  H.cycles t (slot - t.clock + 1);
  H.print_regs t 0;
  H.run_until_stopped t ~engine:0 ~max:100;
  let hist = H.pin_history t ~engine:0 ~from:s ~until:t.clock in
  printf "start at %d, slot %d; pin 0 from clock %d: %s\n" s slot s
    (List.map hist ~f:(fun p -> Int.to_string (p land 1)) |> String.concat);
  print_endline (ticks_str t ~from:s);
  H.print_regs t 0;
  [%expect {|
    HALTED pc=2 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=01 oe=01
    RUNNING pc=10 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=01 oe=01
    start at 34, slot 36; pin 0 from clock 34: 11111111111111111110000
    10@40:ir 11@44:-- 11@48:-- 11@52:ir 12@56:ir
    HALTED pc=12 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=01
    |}]
;;

let%expect_test "R14: a command in the engine's own slot clock acts 4 clocks later" =
  let t = H.setup [ A.alu op_add ~dst_y:false (Imm 1); A.jmp 0 ] in
  H.cycles t 20;
  (* t.clock is now a slot clock of engine 0 *)
  let c = (t.clock + 3) / 4 * 4 in
  drive t (c - t.clock) ~f:(fun _ -> ());
  drive t 12 ~f:(fun t -> at t c t.i.stop 1);
  printf "stop pulsed in slot clock %d\n" c;
  print_endline (ticks_str t ~from:(c - 4));
  printf "%s at pc %d\n" (H.state_name (H.state t 0)) (H.ctx t 0).pc;
  [%expect {|
    stop pulsed in slot clock 28
    1@24:ir 0@28:ir
    STOPPED at pc 1
    |}]
;;

let%expect_test "R15: start wins over stop, stop over resume, in any arrival order" =
  let run name pulses =
    let t = H.setup [ A.alu op_add ~dst_y:false (Imm 1); A.jmp 0 ] in
    H.cycles t 23;
    (* pulses in clocks 1, 2, 3 after a slot clock of engine 0 *)
    let c = (t.clock + 3) / 4 * 4 in
    drive t (c + 1 - t.clock) ~f:(fun _ -> ());
    List.iter pulses ~f:(fun cmds ->
      H.set t.i.start (if List.mem cmds `Start ~equal:Poly.equal then 1 else 0);
      H.set t.i.stop (if List.mem cmds `Stop ~equal:Poly.equal then 1 else 0);
      H.set t.i.resume (if List.mem cmds `Resume ~equal:Poly.equal then 1 else 0);
      H.cycle t);
    H.set t.i.start 0;
    H.set t.i.stop 0;
    H.set t.i.resume 0;
    H.cycles t 8;
    let x = (H.ctx t 0).x in
    printf "%-28s %s x=%d\n" name (H.state_name (H.state t 0)) x
  in
  run "stop and resume together" [ [ `Stop; `Resume ] ];
  run "stop, then resume" [ [ `Stop ]; [ `Resume ] ];
  run "resume, then stop" [ [ `Resume ]; [ `Stop ] ];
  run "start and stop together" [ [ `Start; `Stop ] ];
  run "stop, then start" [ [ `Stop ]; []; [ `Start ] ];
  (* start resets x and runs: 8 clocks after the start slot gives one tick *)
  [%expect {|
    stop and resume together     STOPPED x=3
    stop, then resume            STOPPED x=3
    resume, then stop            STOPPED x=3
    start and stop together      RUNNING x=1
    stop, then start             RUNNING x=1
    |}]
;;

let%expect_test "R16: stop freezes delay, wait counter and input sample" =
  (* Delay: nop [6] takes 7 ticks before the next issue, stop or not. *)
  let delay_ticks ~stop =
    let t = H.setup [ A.nop ~delay:6 (); A.halt () ] in
    let first = first_issue_after (t.clock - 1) in
    drive t 100 ~f:(fun t ->
      if stop
      then (
        at t (first + 9) t.i.stop 1;
        at t (first + 42) t.i.resume 1));
    let ev = H.events t ~engine:0 in
    let k_nop = List.findi_exn ev ~f:(fun _ e -> e.pc = 0 && e.issue) |> fst in
    let k_halt = List.findi_exn ev ~f:(fun _ e -> e.pc = 1 && e.issue) |> fst in
    printf "stop=%b: %s; nop to halt %d ticks\n" stop (ticks_str t ~from:0) (k_halt - k_nop)
  in
  delay_ticks ~stop:false;
  delay_ticks ~stop:true;
  (* Edge: the line is low on the last tick before the stop and rises while
     stopped. The first tick after resume compares with the frozen sample 0,
     so it sees the rising edge at once. *)
  let t = H.setup [ A.wait ~pol:true wait_edge 0; A.halt () ] in
  let first = first_issue_after (t.clock - 1) in
  drive t 60 ~f:(fun t ->
    at t (first + 5) t.i.stop 1;
    at t (first + 25) t.i.resume 1;
    if t.H.clock = first + 15 then H.set_pins_in t ~engine:0 1);
  print_endline (ticks_str t ~from:0);
  [%expect {|
    stop=false: 0@12:ir 1@16:-- 1@20:-- 1@24:-- 1@28:-- 1@32:-- 1@36:-- 1@40:ir; nop to halt 7 ticks
    stop=true: 0@12:ir 1@16:-- 1@20:-- 1@60:-- 1@64:-- 1@68:-- 1@72:-- 1@76:ir; nop to halt 7 ticks
    0@12:i- 0@16:-- 0@44:-r 1@48:ir
    |}]
;;

let%expect_test "R16: stop and resume in any run state; resume re-evaluates the faulting instruction" =
  (* RET with an empty stack faults while pin 0 is high. With the pin low,
     the condition is false, so the re-evaluated RET falls through. *)
  let t =
    H.run
      ~pre:(fun t -> H.set_pins_in t ~engine:0 1)
      [ A.ret ~cond:cond_pin ~idx:0 (); A.set_x 7; A.halt () ]
  in
  H.print_regs t 0;
  H.pulse t t.i.stop 1;
  H.cycles t 4;
  H.print_regs t 0;
  H.set_pins_in t ~engine:0 0;
  H.pulse t t.i.resume 1;
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:100;
  H.print_regs t 0;
  (* Resuming a HALTED engine re-runs the HALT, which halts again. *)
  H.pulse t t.i.resume 1;
  H.cycles t 4;
  printf "after resume: %s\n" (H.state_name (H.state t 0));
  H.cycles t 4;
  printf "next slot: %s pc=%d\n" (H.state_name (H.state t 0)) (H.ctx t 0).pc;
  [%expect {|
    STACK pc=0 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    STOPPED pc=0 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    HALTED pc=2 x=0007 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    after resume: RUNNING
    next slot: HALTED pc=2
    |}]
;;

let%expect_test "R18: host FIFO access is judged against the level at the start of the clock" =
  (* TX full with 0x11, 0x22. The engine pops in the slot clock of its first
     PULL; a host push of 0x33 in that same clock is ignored. *)
  let t =
    H.setup
      ~pre:(fun t ->
        H.tx_push t ~engine:0 0x11;
        H.tx_push t ~engine:0 0x22)
      [ A.pull ()
      ; A.mov mov_dst_x mov_src_osr
      ; A.pull ()
      ; A.mov mov_dst_y mov_src_osr
      ; A.pull ~block:false ()
      ; A.halt ()
      ]
  in
  let first = first_issue_after (t.clock - 1) in
  H.set t.i.tx_data 0x33;
  drive t 60 ~f:(fun t -> at t first t.i.tx_push 1);
  H.print_regs t 0;
  (* RX empty. The engine pushes in the slot clock of PUSH; a host pop in that
     same clock returns nothing and the word stays. *)
  let t = H.setup [ A.set_x 5; A.in_ in_x 8; A.push (); A.halt () ] in
  let first = first_issue_after (t.clock - 1) in
  drive t 40 ~f:(fun t -> at t (first + 8) t.i.rx_pop 1);
  printf "rx_empty=%d\n" (H.geti t.o.core.rx_empty land 1);
  (match H.rx_pop t ~engine:0 with
   | Some w -> printf "pop %08x\n" w
   | None -> print_endline "pop: empty");
  [%expect {|
    HALTED pc=5 x=0011 y=0022 osr=00000022/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    rx_empty=0
    pop 00000005
    |}]
;;

let%expect_test "R16: stop freezes the WAIT ticks and timeout counters" =
  (* WAIT ticks with X = 5 and a timeout of 9: 6 ticks of WAIT, stop or not;
     the timeout does not fire because the counter is frozen too. *)
  let run ~stop =
    let t =
      H.setup
        [ A.set_x 9
        ; A.mov mov_dst_tmo mov_src_x
        ; A.set_x 5
        ; A.wait ~timeout:true ~pol:false wait_ticks 0
        ; A.halt ()
        ]
    in
    let first = first_issue_after (t.clock - 1) in
    drive t 120 ~f:(fun t ->
      if stop
      then (
        at t (first + 18) t.i.stop 1;
        at t (first + 58) t.i.resume 1));
    let wait_ticks = H.events t ~engine:0 |> List.count ~f:(fun e -> e.pc = 3) in
    printf "stop=%b: %s\n  WAIT ticks %d, T=%d\n" stop (ticks_str t ~from:(first + 12))
      wait_ticks (H.ctx t 0).t
  in
  run ~stop:false;
  run ~stop:true;
  [%expect {|
    stop=false: 3@28:i- 3@32:-- 3@36:-- 3@40:-- 3@44:-- 3@48:-r 4@52:ir
      WAIT ticks 6, T=0
    stop=true: 3@28:i- 3@32:-- 3@80:-- 3@84:-- 3@88:-- 3@92:-r 4@96:ir
      WAIT ticks 6, T=0
    |}]
;;
