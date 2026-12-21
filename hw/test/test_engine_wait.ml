(* WAIT, timeouts, every stall source, stop and resume, the debug port, the
   UART example of isa.md section 6, and the v1.1 rulings (isa.md section 8)
   that these exercise: R1 sampling, R2 stalls, R3 side-set, R9 config reset,
   R11 resume timing. *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

(* Runs engine 0 for [clocks] clocks after start, calling [drive t] before
   every clock. *)
let drive_run ?cfg ?pre ?(clocks = 120) ~drive prog =
  let t = H.setup ?cfg ?pre prog in
  for _ = 1 to clocks do
    drive t;
    H.cycle t
  done;
  t
;;

(* One token per tick of engine 0: pc, then i (issue) or -, then r (retire)
   or -. Stall ticks show "--", delay ticks show the next pc with "--". *)
let show_ticks t =
  H.events t ~engine:0
  |> List.map ~f:(fun e ->
    sprintf "%d@%d:%c%c" e.pc e.clock (if e.issue then 'i' else '-') (if e.retire then 'r' else '-'))
  |> String.concat ~sep:" "
  |> print_endline
;;

let pin_at clock v t = if t.H.clock = clock then H.set_pins_in t ~engine:0 v

let%expect_test "WAIT pin: completes at issue if it holds, else on the first tick it does" =
  let t =
    drive_run ~clocks:40 ~drive:(pin_at 21 0x08) [ A.wait ~pol:true wait_pin 3; A.halt () ]
  in
  show_ticks t;
  let t = drive_run ~clocks:30 ~drive:(fun _ -> ()) [ A.wait ~pol:false wait_pin 3; A.halt () ] in
  show_ticks t;
  [%expect
    {|
    0@12:i- 0@16:-- 0@20:-- 0@24:-r 1@28:ir
    0@12:ir 1@16:ir
    |}]
;;

let%expect_test "WAIT edge: previous sample is 0 at start and is taken on delay ticks (R1)" =
  (* Line high from the start: the first sample after start sees a rising
     edge, because the stored previous sample is 0. *)
  let t =
    drive_run ~clocks:30 ~pre:(fun t -> H.set_pins_in t ~engine:0 0x01)
      ~drive:(fun _ -> ())
      [ A.wait ~pol:true wait_edge 0; A.halt () ]
  in
  show_ticks t;
  (* The line rises during the delay ticks of the NOP, so at the WAIT's issue
     the previous sample is already 1: no edge until it falls and rises. *)
  let t =
    drive_run ~clocks:80
      ~drive:(fun t ->
        pin_at 19 0x01 t;
        pin_at 41 0x00 t;
        pin_at 49 0x01 t)
      [ A.nop ~delay:3 (); A.wait ~pol:true wait_edge 0; A.halt () ]
  in
  show_ticks t;
  (* Falling edge *)
  let t =
    drive_run ~clocks:40 ~pre:(fun t -> H.set_pins_in t ~engine:0 0x80)
      ~drive:(pin_at 25 0x00)
      [ A.wait ~pol:false wait_edge 7; A.halt () ]
  in
  show_ticks t;
  [%expect
    {|
    0@12:ir 1@16:ir
    0@12:ir 1@16:-- 1@20:-- 1@24:-- 1@28:i- 1@32:-- 1@36:-- 1@40:-- 1@44:-- 1@48:-- 1@52:-r 2@56:ir
    0@12:i- 0@16:-- 0@20:-- 0@24:-- 0@28:-r 1@32:ir
    |}]
;;

let%expect_test "WAIT pattern, lane status, ticks (pol ignored)" =
  (* pattern: inputs & 0xF0 == 0x50 *)
  let t =
    drive_run ~clocks:50
      ~drive:(fun t ->
        pin_at 20 0x5F t;
        ())
      [ A.set_x 0xF050; A.wait ~pol:true wait_pattern 0; A.halt () ]
  in
  show_ticks t;
  let t =
    drive_run ~clocks:40
      ~drive:(fun t -> if t.H.clock = 21 then H.set t.H.i.lane0.status 0x40)
      [ A.wait ~pol:true wait_lane 6; A.halt () ]
  in
  show_ticks t;
  List.iter [ 0, false; 3, true; 3, false ] ~f:(fun (x, pol) ->
    let t =
      drive_run ~clocks:40 ~drive:(fun _ -> ())
        [ A.set_x x; A.wait ~pol wait_ticks 0; A.halt () ]
    in
    show_ticks t);
  [%expect
    {|
    0@12:ir 1@16:i- 1@20:-r 2@24:ir
    0@12:i- 0@16:-- 0@20:-- 0@24:-r 1@28:ir
    0@12:ir 1@16:ir 2@20:ir
    0@12:ir 1@16:i- 1@20:-- 1@24:-- 1@28:-r 2@32:ir
    0@12:ir 1@16:i- 1@20:-- 1@24:-- 1@28:-r 2@32:ir
    |}]
;;

let%expect_test "WAIT 0 flag with consume sets that flag only" =
  (* isa.md 4.2: with consume the flag is written to !pol, here 1. All
     flags start at 0, so each wait completes at once. The other seven
     flags must stay 0 (mutation survivors 8 and 29 widened this mask). *)
  List.iter (List.range 0 8) ~f:(fun k ->
    let t = H.create () in
    H.load t [ A.wait ~pol:false wait_flag (0x8 lor k); A.halt () ];
    H.configure t ~engine:0 H.default_cfg;
    H.start t [ 0 ];
    H.cycles t 40;
    printf "F%d: flags=%02x %s\n" k (H.flags t) (H.state_name (H.state t 0)));
  [%expect {|
    F0: flags=01 HALTED
    F1: flags=02 HALTED
    F2: flags=04 HALTED
    F3: flags=08 HALTED
    F4: flags=10 HALTED
    F5: flags=20 HALTED
    F6: flags=40 HALTED
    F7: flags=80 HALTED
    |}]
;;

let%expect_test "WAIT flag with consume synchronizes two engines" =
  let t = H.create () in
  H.load t [ A.nop ~delay:4 (); A.evt evt_sig 0x04; A.halt () ];
  H.load t ~addr:10 [ A.wait ~pol:true wait_flag (0x8 lor 2); A.halt () ];
  H.configure t ~engine:0 H.default_cfg;
  H.configure t ~engine:1 { H.default_cfg with entry = 10 };
  H.start t [ 0; 1 ];
  H.cycles t 60;
  List.iter [ 0; 1 ] ~f:(fun e ->
    printf "engine %d: %s\n" e
      (H.events t ~engine:e
       |> List.map ~f:(fun ev ->
         sprintf "%d@%d:%c%c" ev.pc ev.clock (if ev.issue then 'i' else '-')
           (if ev.retire then 'r' else '-'))
       |> String.concat ~sep:" "));
  printf "flags=%02x state1=%s\n" (H.flags t) (H.state_name (H.state t 1));
  (* Engine 0 sets F2 in its slot clock; engine 1 sees it in its next slot,
     one clock later, and consumes it. *)
  [%expect
    {|
    engine 0: 0@20:ir 1@24:-- 1@28:-- 1@32:-- 1@36:-- 1@40:ir 2@44:ir
    engine 1: 10@21:i- 10@25:-- 10@29:-- 10@33:-- 10@37:-- 10@41:-r 11@45:ir
    flags=00 state1=HALTED
    |}]
;;

let%expect_test "timed WAIT: T, the counter, and delay after completion" =
  let run tmo ~release =
    let t =
      drive_run ~clocks:60
        ~drive:(fun t -> Option.iter release ~f:(fun c -> pin_at c 0x01 t))
        [ A.set_x tmo
        ; A.mov mov_dst_tmo mov_src_x
        ; A.wait ~timeout:true ~pol:true ~delay:2 wait_pin 0
        ; A.halt ()
        ]
    in
    show_ticks t;
    printf "T=%d\n" (H.ctx t 0).t
  in
  (* TMO = 0, false: one check, times out at once *)
  run 0 ~release:None;
  (* TMO = 2, false: checked on 3 ticks, times out on the third *)
  run 2 ~release:None;
  (* TMO = 5, true on the second tick: completes, T stays 0 *)
  run 5 ~release:(Some 26);
  [%expect
    {|
    0@16:ir 1@20:ir 2@24:ir 3@28:-- 3@32:-- 3@36:ir
    T=1
    0@16:ir 1@20:ir 2@24:i- 2@28:-- 2@32:-r 3@36:-- 3@40:-- 3@44:ir
    T=1
    0@16:ir 1@20:ir 2@24:i- 2@28:-r 3@32:-- 3@36:-- 3@40:ir
    T=0
    |}]
;;

let%expect_test "side-set applies while an instruction stalls and wins over its write (R3)" =
  let cfg = { H.default_cfg with side_count = 2; out_right = true; autopull = true } in
  let t =
    drive_run ~cfg ~clocks:40
      ~drive:(fun t -> if t.H.clock = 21 then H.tx_push t ~engine:0 0xFF)
      [ A.out out_pins 2 ~side:0b10; A.halt () ]
  in
  show_ticks t;
  let first = fst (List.hd_exn (H.issues t ~engine:0)) in
  printf "pins: %s\n"
    (H.pin_history t ~engine:0 ~from:first ~until:(first + 18)
     |> List.map ~f:(sprintf "%x") |> String.concat ~sep:"");
  (* side-set drives pin 1 high and pin 0 low from the issue tick; the OUT
     writes 11 on pins 0 and 1 when it completes, but side-set wins. *)
  [%expect
    {|
    0@12:i- 0@16:-- 0@20:-- 0@24:-r 1@28:ir
    pins: 022222222222222222
    |}]
;;

(* Each stall source: the instruction has delay 2, so after it completes the
   next issue comes exactly 3 ticks later (R2 and the timing contract). *)
let%expect_test "every stall source, then delay counted from completion" =
  let show name ?cfg ?(pre = fun _ -> ()) ?(at = 30) ~release prog_head =
    let t =
      drive_run ?cfg ~pre ~clocks:70
        ~drive:(fun t -> if t.H.clock = at then release t)
        (prog_head @ [ A.halt () ])
    in
    printf "%-12s " name;
    show_ticks t;
    H.print_regs t 0
  in
  show "pull block" ~release:(fun t -> H.tx_push t ~engine:0 0x1234)
    [ A.pull ~delay:2 () ];
  show "push block" ~at:50
    ~release:(fun t -> ignore (H.rx_pop t ~engine:0 : int option))
    [ A.push (); A.push (); A.set_x 9; A.in_ in_x 4; A.push ~delay:2 () ];
  show "out autopull"
    ~cfg:{ H.default_cfg with autopull = true; out_right = true }
    ~release:(fun t -> H.tx_push t ~engine:0 0xF)
    [ A.out out_pins 4 ~delay:2 ];
  show "in autopush" ~at:50
    ~cfg:{ H.default_cfg with autopush = true; push_bits = 8 }
    ~release:(fun t -> ignore (H.rx_pop t ~engine:0 : int option))
    [ A.push (); A.push (); A.set_x 0xAB; A.in_ in_x 8 ~delay:2 ];
  show "out lane"
    ~cfg:{ H.default_cfg with out_right = true }
    ~pre:(fun t -> H.set t.H.i.lane0.tx_room 4)
    ~release:(fun t -> H.set t.H.i.lane0.tx_room 8)
    [ A.set_x 0x5A; A.mov mov_dst_osr mov_src_x; A.out out_lane 8 ~delay:2 ];
  show "in lane"
    ~pre:(fun t ->
      H.set t.H.i.lane0.rx_count 3;
      H.set t.H.i.lane0.rx_data 0x3C)
    ~release:(fun t -> H.set t.H.i.lane0.rx_count 6)
    [ A.in_ in_lane 6 ~delay:2 ];
  show "crc emit"
    ~pre:(fun t -> H.set t.H.i.lane0.crc_emit_ready 0)
    ~release:(fun t -> H.set t.H.i.lane0.crc_emit_ready 1)
    [ A.lane lane_crc_emit 0 ~delay:2 ];
  [%expect {|
    pull block   0@12:i- 0@16:-- 0@20:-- 0@24:-- 0@28:-- 0@32:-r 1@36:-- 1@40:-- 1@44:ir
    HALTED pc=1 x=0000 y=0000 osr=00001234/32 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    push block   0@16:ir 1@20:ir 2@24:ir 3@28:ir 4@32:i- 4@36:-- 4@40:-- 4@44:-- 4@48:-- 4@52:-r 5@56:-- 5@60:-- 5@64:ir
    HALTED pc=5 x=0009 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    out autopull 0@12:i- 0@16:-- 0@20:-- 0@24:-- 0@28:-- 0@32:-r 1@36:-- 1@40:-- 1@44:ir
    HALTED pc=1 x=0000 y=0000 osr=00000000/28 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=0f oe=00
    in autopush  0@16:ir 1@20:ir 2@24:ir 3@28:i- 3@32:-- 3@36:-- 3@40:-- 3@44:-- 3@48:-- 3@52:-r 4@56:-- 4@60:-- 4@64:ir
    HALTED pc=4 x=00ab y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    out lane     0@16:ir 1@20:ir 2@24:i- 2@28:-- 2@32:-r 3@36:-- 3@40:-- 3@44:ir
    HALTED pc=3 x=005a y=0000 osr=00000000/24 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    in lane      0@12:i- 0@16:-- 0@20:-- 0@24:-- 0@28:-- 0@32:-r 1@36:-- 1@40:-- 1@44:ir
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=0000003c/6 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    crc emit     0@12:i- 0@16:-- 0@20:-- 0@24:-- 0@28:-- 0@32:-r 1@36:-- 1@40:-- 1@44:ir
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "stop freezes an engine, resume restarts it at s + 4 with the divider cleared (R11)" =
  let t =
    H.setup ~cfg:{ H.default_cfg with div = 0x200 }
      [ A.alu op_add ~dst_y:false (Imm 1); A.jmp 0 ]
  in
  H.cycles t 40;
  let stop_clock = t.clock in
  H.pulse t t.i.stop 1;
  H.cycles t 3;
  let frozen = H.ctx t 0 in
  H.cycles t 40;
  let later = H.ctx t 0 in
  printf "stop at %d: %s, x %d then %d, pc %d then %d\n" stop_clock
    (H.state_name later.state) frozen.x later.x frozen.pc later.pc;
  let resume_clock = t.clock in
  H.pulse t t.i.resume 1;
  H.cycles t 20;
  let after =
    H.events t ~engine:0 |> List.filter ~f:(fun e -> e.clock > resume_clock)
    |> List.map ~f:(fun e -> Int.to_string e.clock) |> String.concat ~sep:" "
  in
  printf "resume at %d: ticks at %s\n" resume_clock after;
  [%expect {|
    stop at 47: STOPPED, x 3 then 3, pc 1 then 1
    resume at 91: ticks at 96 104
    |}]
;;

let%expect_test "debug read port" =
  let t =
    H.run
      ~pre:(fun t -> H.tx_push t ~engine:0 0xCAFEF00D)
      [ A.set_x 0x1234
      ; A.set_y 0xBEEF
      ; A.pull ()
      ; A.in_ in_x 8
      ; A.mov mov_dst_tmo mov_src_y
      ; A.evt evt_irq 0x5C
      ; A.alu op_cmp ~dst_y:false (Imm 0x1234)
      ; A.call 8
      ; A.halt ~delay:0 ()
      ]
  in
  H.set t.i.dbg_engine 0;
  for r = 0 to 7 do
    H.set t.i.dbg_reg r;
    H.cycle t;
    printf "reg %d = %08x\n" r (H.geti t.ob.core.dbg_data)
  done;
  [%expect {|
    reg 0 = 00000008
    reg 1 = 00001234
    reg 2 = 0000beef
    reg 3 = cafef00d
    reg 4 = 00000034
    reg 5 = 09082032
    reg 6 = 0000beef
    reg 7 = 00005c00
    |}]
;;

let%expect_test "UART transmit example of isa.md section 6" =
  let cfg =
    { H.default_cfg with
      side_count = 1
    ; out_right = true
    ; pull_bits = 8
    ; wrap_bottom = 1
    ; wrap_top = 5
    }
  in
  let prog =
    [ A.set_pindirs ~mask:1 1 ~side:1
    ; A.pull ~side:1 ()
    ; A.set_x 7 ~side:0 ~delay:1
    ; A.out out_pins 1
    ; A.jmp ~cond:cond_x_dec 3
    ; A.nop ~side:1 ()
    ]
  in
  let t =
    drive_run ~cfg ~clocks:140
      ~drive:(fun t -> if t.H.clock = 30 then H.tx_push t ~engine:0 0xA5)
      prog
  in
  (* Line level at each tick, one character per tick (DIV = 1.0: 4 clocks). *)
  let ticks = H.events t ~engine:0 |> List.map ~f:(fun e -> e.clock) in
  let line =
    List.map ticks ~f:(fun c ->
      match H.pin_history t ~engine:0 ~from:(c + 1) ~until:(c + 2) with
      | [ p ] -> if p land 1 = 1 then '1' else '0'
      | _ -> '?')
    |> String.of_list
  in
  printf "line per tick: %s\noe=%02x\n" line (H.ctx t 0).pins_oe;
  [%expect {|
    line per tick: 1111100110011000011001111111111111
    oe=01
    |}]
;;

let%expect_test "config reset values (R9): shift right by default" =
  let t = H.create () in
  H.load t
    [ A.set_x 5
    ; A.in_ in_x 4 (* IN_RIGHT = 1: 50000000 *)
    ; A.mov mov_dst_osr mov_src_x
    ; A.out out_y 1 (* OUT_RIGHT = 1: low bit *)
    ; A.halt ()
    ];
  H.start t [ 0 ];
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:100;
  H.print_regs t 0;
  [%expect {| HALTED pc=4 x=0005 y=0001 osr=00000002/31 isr=50000000/4 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;
