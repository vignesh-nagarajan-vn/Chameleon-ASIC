(* Conditions, CALL and RET, wrap, ALU, events, lanes, HALT and reserved
   encodings (isa.md sections 3, 4.1, 4.4, 4.5, 4.6). *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

(* Runs [setup], then [jmp cond idx taken]. The taken path sets pin 0 high.
   Returns whether the jump was taken and X, Y afterwards. *)
let jump_taken ?(pre = fun _ -> ()) ?(idx = 0) ~setup cond =
  let n = List.length setup in
  let prog =
    setup
    @ [ A.jmp ~cond ~idx (n + 3); A.halt (); A.halt (); A.set_pins ~mask:1 1; A.halt () ]
  in
  let t = H.run ~pre prog in
  let c = H.ctx t 0 in
  c.pins_out land 1 = 1, c.x, c.y
;;

let%expect_test "every JMP condition, both outcomes" =
  let cases =
    [ "always", cond_always, [], (fun _ -> ())
    ; "!x x=0", cond_not_x, [ A.set_x 0 ], (fun _ -> ())
    ; "!x x=1", cond_not_x, [ A.set_x 1 ], (fun _ -> ())
    ; "x-- x=0", cond_x_dec, [ A.set_x 0 ], (fun _ -> ())
    ; "x-- x=5", cond_x_dec, [ A.set_x 5 ], (fun _ -> ())
    ; "!y y=0", cond_not_y, [ A.set_y 0 ], (fun _ -> ())
    ; "!y y=2", cond_not_y, [ A.set_y 2 ], (fun _ -> ())
    ; "y-- y=0", cond_y_dec, [ A.set_y 0 ], (fun _ -> ())
    ; "y-- y=2", cond_y_dec, [ A.set_y 2 ], (fun _ -> ())
    ; "x!=y equal", cond_x_ne_y, [ A.set_x 7; A.set_y 7 ], (fun _ -> ())
    ; "x!=y differ", cond_x_ne_y, [ A.set_x 7; A.set_y 8 ], (fun _ -> ())
    ; "pin 5 high", cond_pin, [], (fun t -> H.set_pins_in t ~engine:0 0x20)
    ; "pin 5 low", cond_pin, [], (fun t -> H.set_pins_in t ~engine:0 0xDF)
    ; "!pin 5 high", cond_not_pin, [], (fun t -> H.set_pins_in t ~engine:0 0x20)
    ; "!pin 5 low", cond_not_pin, [], (fun t -> H.set_pins_in t ~engine:0 0xDF)
    ; "osre empty", cond_osre, [], (fun _ -> ())
    ; "osre full", cond_osre, [ A.mov mov_dst_osr mov_src_null ], (fun _ -> ())
    ; "!osre empty", cond_not_osre, [], (fun _ -> ())
    ; "!osre full", cond_not_osre, [ A.mov mov_dst_osr mov_src_null ], (fun _ -> ())
    ; "z set", cond_z, [ A.alu op_cmp ~dst_y:false (Imm 0) ], (fun _ -> ())
    ; "z clear", cond_z, [ A.alu op_cmp ~dst_y:false (Imm 1) ], (fun _ -> ())
    ; "!z set", cond_not_z, [ A.alu op_cmp ~dst_y:false (Imm 0) ], (fun _ -> ())
    ; "!z clear", cond_not_z, [ A.alu op_cmp ~dst_y:false (Imm 1) ], (fun _ -> ())
    ; "c set", cond_c, [ A.alu op_cmp ~dst_y:false (Imm 0) ], (fun _ -> ())
    ; "c clear", cond_c, [ A.alu op_cmp ~dst_y:false (Imm 1) ], (fun _ -> ())
    ; "!c set", cond_not_c, [ A.alu op_cmp ~dst_y:false (Imm 0) ], (fun _ -> ())
    ; "!c clear", cond_not_c, [ A.alu op_cmp ~dst_y:false (Imm 1) ], (fun _ -> ())
    ; "t set", cond_t, [ A.wait ~timeout:true ~pol:true wait_pin 0 ], (fun _ -> ())
    ; "t clear", cond_t, [], (fun _ -> ())
    ; "!t set", cond_not_t, [ A.wait ~timeout:true ~pol:true wait_pin 0 ], (fun _ -> ())
    ; "!t clear", cond_not_t, [], (fun _ -> ())
    ; "flag 5 set", cond_flag, [ A.evt evt_sig 0x20 ], (fun _ -> ())
    ; "flag 5 clear", cond_flag, [ A.evt evt_sig 0xDF ], (fun _ -> ())
    ; "!flag 5 set", cond_not_flag, [ A.evt evt_sig 0x20 ], (fun _ -> ())
    ; "!flag 5 clear", cond_not_flag, [ A.evt evt_sig 0xDF ], (fun _ -> ())
    ; ( "lane 5 set (lane 1)"
      , cond_lane
      , [ A.lane lane_sel 1 ]
      , (fun t -> H.set t.H.i.lane1.status 0x20) )
    ; ( "lane 5 clear (set in lane 0 only)"
      , cond_lane
      , [ A.lane lane_sel 1 ]
      , (fun t -> H.set t.H.i.lane0.status 0x20) )
    ; "!lane 5 set", cond_not_lane, [], (fun t -> H.set t.H.i.lane0.status 0x20)
    ; "!lane 5 clear", cond_not_lane, [], (fun _ -> ())
    ; "txe empty", cond_txe, [], (fun _ -> ())
    ; "txe not empty", cond_txe, [], (fun t -> H.tx_push t ~engine:0 1)
    ; "rxf full", cond_rxf, [ A.push (); A.push (); A.push (); A.push () ], (fun _ -> ())
    ; "rxf not full", cond_rxf, [ A.push (); A.push (); A.push () ], (fun _ -> ())
    ]
  in
  List.iter cases ~f:(fun (name, cond, setup, pre) ->
    let taken, x, y = jump_taken ~pre ~idx:5 ~setup cond in
    printf "%-34s %-9s x=%04x y=%04x\n" name (if taken then "taken" else "not taken") x y);
  [%expect
    {|
    always                             taken     x=0000 y=0000
    !x x=0                             taken     x=0000 y=0000
    !x x=1                             not taken x=0001 y=0000
    x-- x=0                            not taken x=ffff y=0000
    x-- x=5                            taken     x=0004 y=0000
    !y y=0                             taken     x=0000 y=0000
    !y y=2                             not taken x=0000 y=0002
    y-- y=0                            not taken x=0000 y=ffff
    y-- y=2                            taken     x=0000 y=0001
    x!=y equal                         not taken x=0007 y=0007
    x!=y differ                        taken     x=0007 y=0008
    pin 5 high                         taken     x=0000 y=0000
    pin 5 low                          not taken x=0000 y=0000
    !pin 5 high                        not taken x=0000 y=0000
    !pin 5 low                         taken     x=0000 y=0000
    osre empty                         taken     x=0000 y=0000
    osre full                          not taken x=0000 y=0000
    !osre empty                        not taken x=0000 y=0000
    !osre full                         taken     x=0000 y=0000
    z set                              taken     x=0000 y=0000
    z clear                            not taken x=0000 y=0000
    !z set                             not taken x=0000 y=0000
    !z clear                           taken     x=0000 y=0000
    c set                              taken     x=0000 y=0000
    c clear                            not taken x=0000 y=0000
    !c set                             not taken x=0000 y=0000
    !c clear                           taken     x=0000 y=0000
    t set                              taken     x=0000 y=0000
    t clear                            not taken x=0000 y=0000
    !t set                             not taken x=0000 y=0000
    !t clear                           taken     x=0000 y=0000
    flag 5 set                         taken     x=0000 y=0000
    flag 5 clear                       not taken x=0000 y=0000
    !flag 5 set                        not taken x=0000 y=0000
    !flag 5 clear                      taken     x=0000 y=0000
    lane 5 set (lane 1)                taken     x=0000 y=0000
    lane 5 clear (set in lane 0 only)  not taken x=0000 y=0000
    !lane 5 set                        not taken x=0000 y=0000
    !lane 5 clear                      taken     x=0000 y=0000
    txe empty                          taken     x=0000 y=0000
    txe not empty                      not taken x=0000 y=0000
    rxf full                           taken     x=0000 y=0000
    rxf not full                       not taken x=0000 y=0000
    |}]
;;

let%expect_test "CALL and RET nest two deep; conditions on CALL and RET" =
  (* 2: call 10       10: call x-- 20 (x = 1: taken)   20: ret !y (y = 0: taken)
     3: halt          11: ret                          21: halt *)
  let t = H.create () in
  H.load t [ A.set_y 0; A.set_x 1; A.call 10; A.halt () ];
  H.load t ~addr:10 [ A.call ~cond:cond_x_dec 20; A.ret (); A.halt () ];
  H.load t ~addr:20 [ A.ret ~cond:cond_not_y (); A.halt () ];
  H.configure t ~engine:0 H.default_cfg;
  H.start t [ 0 ];
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:200;
  List.iter (H.issues t ~engine:0) ~f:(fun (_, pc) -> printf "%d " pc);
  print_endline "";
  H.print_regs t 0;
  [%expect
    {|
    0 1 2 10 20 11 3
    HALTED pc=3 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "CALL pushes the wrapped return address; stack depth 2" =
  let t = H.create () in
  (* wrap 4..6: the CALL at 6 returns to 4, not 7 *)
  H.load t [ A.set_x 1 ];
  H.load t ~addr:4 [ A.jmp ~cond:cond_not_x 8; A.set_x 0; A.call 10; A.halt () ];
  H.load t ~addr:8 [ A.halt () ];
  H.load t ~addr:10 [ A.ret () ];
  H.configure t ~engine:0 { H.default_cfg with wrap_bottom = 4; wrap_top = 6 };
  H.start t [ 0 ];
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:200;
  List.iter (H.issues t ~engine:0) ~f:(fun (_, pc) -> printf "%d " pc);
  print_endline "";
  H.print_regs t 0;
  [%expect
    {|
    0 1 2 3 4 5 6 10 4 8
    HALTED pc=8 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "stack errors halt with STACK and change nothing else" =
  (* Third nested CALL: full. Side-set and x-- are not applied. *)
  let cfg = { H.default_cfg with side_count = 1 } in
  let t =
    H.run
      ~cfg
      [ A.set_x 3; A.call 2; A.call 3; A.call ~cond:cond_x_dec ~side:1 4; A.halt () ]
  in
  H.print_regs t 0;
  (* RET with an empty stack *)
  let t = H.run ~cfg [ A.ret ~side:1 () ] in
  H.print_regs t 0;
  (* A false condition does not touch the stack, so no error *)
  let t = H.run ~cfg [ A.ret ~cond:cond_x_ne_y (); A.set_x 0; A.halt () ] in
  H.print_regs t 0;
  [%expect
    {|
    STACK pc=3 x=0003 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=2 lsel=0 out=00 oe=00
    STACK pc=0 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    HALTED pc=2 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "wrap: PC advance wraps, taken jumps do not" =
  let t = H.create () in
  H.load
    t
    ~addr:0
    [ A.set_x 2; A.nop (); A.nop (); A.jmp ~cond:cond_x_dec 1; A.halt (); A.halt () ];
  H.configure t ~engine:0 { H.default_cfg with wrap_bottom = 1; wrap_top = 2 };
  H.start t [ 0 ];
  H.cycles t 4;
  H.cycles t (4 * 10);
  List.iter (H.issues t ~engine:0) ~f:(fun (_, pc) -> printf "%d " pc);
  [%expect {| 0 1 2 1 2 1 2 1 2 1 |}]
;;

let%expect_test "ALU results and flags" =
  let cases =
    (* op, x, y, src, writes y *)
    [ op_add, 0xFFFF, 0, A.Imm 1, false
    ; op_add, 0x1234, 0x1111, A.Y, false
    ; op_add, 0x8000, 0x8000, A.X, true
    ; op_sub, 5, 0, A.Imm 5, false
    ; op_sub, 5, 0, A.Imm 6, false
    ; op_sub, 0, 9, A.X, true
    ; op_and, 0xF0F0, 0x0FF0, A.Y, false
    ; op_or, 0xF000, 0x000F, A.Y, false
    ; op_xor, 0xFFFF, 0, A.Imm 0xFFFF, false
    ; op_shl, 0x8001, 0, A.Imm 1, false
    ; op_shl, 0x8001, 0, A.Imm 0, false
    ; op_shl, 0x0001, 0, A.Imm 15, false
    ; op_shl, 0x0001, 0, A.Imm 16, false
    ; op_shl, 0x0003, 0, A.Imm 17, false
    ; op_shl, 0x0003, 0, A.Imm 0x21, false
    ; op_shr, 0x8001, 0, A.Imm 1, false
    ; op_shr, 0x8000, 0, A.Imm 15, false
    ; op_shr, 0x8000, 0, A.Imm 16, false
    ; op_shr, 0xFFFF, 0, A.Imm 17, false
    ; op_shr, 0x1234, 4, A.Y, false
    ; op_cmp, 3, 0, A.Imm 3, false
    ; op_cmp, 3, 0, A.Imm 4, false
    ]
  in
  List.iter cases ~f:(fun (op, x, y, src, dst_y) ->
    (* Set C first, so "unchanged" is visible: ADD FFFF + 1 sets it. *)
    let prog =
      [ A.set_x 0xFFFF
      ; A.alu op_add ~dst_y:false (Imm 1)
      ; A.set_x x
      ; A.set_y y
      ; A.alu op ~dst_y src
      ; A.halt ()
      ]
    in
    let t = H.run prog in
    let c = H.ctx t 0 in
    let name =
      match op with
      | 16 -> "add"
      | 17 -> "sub"
      | 18 -> "and"
      | 19 -> "or"
      | 20 -> "xor"
      | 21 -> "shl"
      | 22 -> "shr"
      | _ -> "cmp"
    in
    let src =
      match src with
      | A.Imm v -> sprintf "#%x" v
      | X -> "x"
      | Y -> "y"
    in
    printf
      "%s %s %04x,%04x src %-5s -> x=%04x y=%04x z=%d c=%d\n"
      name
      (if dst_y then "y" else "x")
      x
      y
      src
      c.x
      c.y
      c.z
      c.c);
  [%expect
    {|
    add x ffff,0000 src #1    -> x=0000 y=0000 z=1 c=1
    add x 1234,1111 src y     -> x=2345 y=1111 z=0 c=0
    add y 8000,8000 src x     -> x=8000 y=0000 z=1 c=1
    sub x 0005,0000 src #5    -> x=0000 y=0000 z=1 c=1
    sub x 0005,0000 src #6    -> x=ffff y=0000 z=0 c=0
    sub y 0000,0009 src x     -> x=0000 y=0009 z=0 c=1
    and x f0f0,0ff0 src y     -> x=00f0 y=0ff0 z=0 c=1
    or x f000,000f src y     -> x=f00f y=000f z=0 c=1
    xor x ffff,0000 src #ffff -> x=0000 y=0000 z=1 c=1
    shl x 8001,0000 src #1    -> x=0002 y=0000 z=0 c=1
    shl x 8001,0000 src #0    -> x=8001 y=0000 z=0 c=1
    shl x 0001,0000 src #f    -> x=8000 y=0000 z=0 c=0
    shl x 0001,0000 src #10   -> x=0000 y=0000 z=1 c=1
    shl x 0003,0000 src #11   -> x=0000 y=0000 z=1 c=0
    shl x 0003,0000 src #21   -> x=0006 y=0000 z=0 c=0
    shr x 8001,0000 src #1    -> x=4000 y=0000 z=0 c=1
    shr x 8000,0000 src #f    -> x=0001 y=0000 z=0 c=0
    shr x 8000,0000 src #10   -> x=0000 y=0000 z=1 c=1
    shr x ffff,0000 src #11   -> x=0000 y=0000 z=1 c=0
    shr x 1234,0004 src y     -> x=0123 y=0004 z=0 c=0
    cmp x 0003,0000 src #3    -> x=0003 y=0000 z=1 c=1
    cmp x 0003,0000 src #4    -> x=0003 y=0000 z=0 c=0
    |}]
;;

let%expect_test "EVT sig, clr, irq; host clears the sticky irq" =
  let t =
    H.run [ A.evt evt_sig 0x0F; A.evt evt_clr 0x05; A.evt evt_irq 0xA7; A.halt () ]
  in
  printf
    "flags=%02x irq=%d code=%02x\n"
    (H.flags t)
    (H.geti t.o.core.irq)
    (H.geti (List.hd_exn t.o.core.irq_code));
  H.pulse t t.i.sticky_clear 1;
  printf "after clear irq=%d\n" (H.geti t.o.core.irq);
  [%expect
    {|
    flags=0a irq=1 code=a7
    after clear irq=0
    |}]
;;

let%expect_test "LANE commands go to the selected lane" =
  let t =
    H.run
      [ A.lane lane_mode 0x4ABC
      ; A.lane lane_sel 1
      ; A.lane lane_crc_reset 3
      ; A.lane lane_crc_emit 0
      ; A.lane lane_line 2
      ; A.lane lane_rx_arm 0
      ; A.halt ()
      ]
  in
  List.iter (List.rev t.lane_cmds) ~f:(fun { lc_clock; lc } ->
    printf "clock %d %s\n" lc_clock (Sexp.to_string ([%sexp_of: int Engine.Lane_cmd.t] lc)));
  [%expect
    {|
    clock 16 ((lane 0)(tx_push 0)(tx_n 0)(tx_data 0)(rx_take 0)(rx_n 0)(mode_we 1)(mode 19132)(crc_reset 0)(crc_emit 0)(line_we 0)(line 0)(rx_arm 0))
    clock 24 ((lane 1)(tx_push 0)(tx_n 0)(tx_data 0)(rx_take 0)(rx_n 0)(mode_we 0)(mode 0)(crc_reset 3)(crc_emit 0)(line_we 0)(line 0)(rx_arm 0))
    clock 28 ((lane 1)(tx_push 0)(tx_n 0)(tx_data 0)(rx_take 0)(rx_n 0)(mode_we 0)(mode 0)(crc_reset 0)(crc_emit 1)(line_we 0)(line 0)(rx_arm 0))
    clock 32 ((lane 1)(tx_push 0)(tx_n 0)(tx_data 0)(rx_take 0)(rx_n 0)(mode_we 0)(mode 0)(crc_reset 0)(crc_emit 0)(line_we 1)(line 2)(rx_arm 0))
    clock 36 ((lane 1)(tx_push 0)(tx_n 0)(tx_data 0)(rx_take 0)(rx_n 0)(mode_we 0)(mode 0)(crc_reset 0)(crc_emit 0)(line_we 0)(line 0)(rx_arm 1))
    |}]
;;

let%expect_test "OUT lane, IN lane and IN crc" =
  let pre t =
    H.set t.H.i.lane0.rx_data 0xFFFF_FF2D;
    H.set t.H.i.lane0.rx_count 8;
    H.set t.H.i.lane0.crc 0x1234_5678
  in
  let t =
    H.run
      ~cfg:{ H.default_cfg with out_right = true }
      ~pre:(fun t ->
        pre t;
        H.tx_push t ~engine:0 0xA5)
      [ A.pull (); A.out out_lane 8; A.in_ in_lane 6; A.in_ in_crc 16; A.halt () ]
  in
  List.iter (List.rev t.lane_cmds) ~f:(fun { lc_clock; lc } ->
    printf
      "clock %d lane %d tx_push %d n %d data %x rx_take %d n %d\n"
      lc_clock
      lc.lane
      lc.tx_push
      lc.tx_n
      lc.tx_data
      lc.rx_take
      lc.rx_n);
  H.print_regs t 0;
  [%expect
    {|
    clock 20 lane 0 tx_push 1 n 8 data a5 rx_take 0 n 0
    clock 24 lane 0 tx_push 0 n 0 data 0 rx_take 1 n 6
    HALTED pc=4 x=0000 y=0000 osr=00000000/24 isr=002d5678/22 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "HALT keeps pins and PC" =
  let t = H.run [ A.set_pins ~mask:0xFF 0x81; A.set_pindirs ~mask:0xFF 0xFF; A.halt ~delay:5 () ] in
  H.print_regs t 0;
  H.cycles t 20;
  H.print_regs t 0;
  [%expect
    {|
    HALTED pc=2 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=81 oe=ff
    HALTED pc=2 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=81 oe=ff
    |}]
;;

let%expect_test "reserved encodings halt with ILLEGAL and change nothing" =
  let enc op operands = A.enc op operands ~side:1 in
  let reserved =
    List.map [ 13; 14; 15; 24; 25; 26; 27; 28; 29; 31 ] ~f:(fun op ->
      sprintf "op %d" op, enc op 0)
    @ List.map [ 22; 31 ] ~f:(fun c ->
      sprintf "jmp cond %d" c, enc op_jmp ((c lsl 13) lor 1))
    @ [ "call cond 22", enc op_call (22 lsl 13)
      ; "ret cond 30", enc op_ret (30 lsl 13)
      ; "mov dst 9", enc op_mov ((9 lsl 14) lor (1 lsl 10))
      ; "mov dst 15", enc op_mov (15 lsl 14)
      ; "mov src 9", enc op_mov ((2 lsl 14) lor (9 lsl 10))
      ; "mov op 3", enc op_mov ((2 lsl 14) lor (1 lsl 10) lor (3 lsl 8))
      ; "lane sub 6", enc op_lane (6 lsl 15)
      ; "lane sub 7", enc op_lane (7 lsl 15)
      ; "evt action 3", enc op_evt ((3 lsl 16) lor 0xFF)
      ; "wait src 6", enc op_wait (6 lsl 12)
      ; "wait src 15", enc op_wait ((15 lsl 12) lor (1 lsl 16))
      ]
  in
  let cfg = { H.default_cfg with side_count = 1 } in
  List.iter reserved ~f:(fun (name, word) ->
    let t = H.run ~cfg [ A.set_x 0x55; word; A.halt () ] in
    let c = H.ctx t 0 in
    printf "%-13s %s pc=%d x=%04x out=%02x flags=%02x\n" name (H.state_name c.state) c.pc c.x c.pins_out (H.flags t));
  [%expect
    {|
    op 13         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 14         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 15         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 24         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 25         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 26         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 27         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 28         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 29         ILLEGAL pc=1 x=0055 out=00 flags=00
    op 31         ILLEGAL pc=1 x=0055 out=00 flags=00
    jmp cond 22   ILLEGAL pc=1 x=0055 out=00 flags=00
    jmp cond 31   ILLEGAL pc=1 x=0055 out=00 flags=00
    call cond 22  ILLEGAL pc=1 x=0055 out=00 flags=00
    ret cond 30   ILLEGAL pc=1 x=0055 out=00 flags=00
    mov dst 9     ILLEGAL pc=1 x=0055 out=00 flags=00
    mov dst 15    ILLEGAL pc=1 x=0055 out=00 flags=00
    mov src 9     ILLEGAL pc=1 x=0055 out=00 flags=00
    mov op 3      ILLEGAL pc=1 x=0055 out=00 flags=00
    lane sub 6    ILLEGAL pc=1 x=0055 out=00 flags=00
    lane sub 7    ILLEGAL pc=1 x=0055 out=00 flags=00
    evt action 3  ILLEGAL pc=1 x=0055 out=00 flags=00
    wait src 6    ILLEGAL pc=1 x=0055 out=00 flags=00
    wait src 15   ILLEGAL pc=1 x=0055 out=00 flags=00
    |}]
;;
