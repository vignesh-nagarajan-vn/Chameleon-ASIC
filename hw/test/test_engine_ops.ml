(* One test per instruction group of isa.md section 4. Expected values were
   worked out by hand from the spec before the first run. *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

let show ?cfg ?pre prog =
  let t = H.run ?cfg ?pre prog in
  H.print_regs t 0;
  t
;;

let%expect_test "SET pins, pindirs, x, y" =
  ignore
    (show
       [ A.set_pins ~mask:0xF0 0xFF
       ; A.set_pins ~mask:0x0F 0x05
       ; A.set_pindirs ~mask:0xFF 0x3C
       ; A.set_pindirs ~mask:0x0C 0x00
       ; A.set_x 0xBEEF
       ; A.set_y 0x1234
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=6 x=beef y=1234 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=f5 oe=30 |}]
;;

let%expect_test "side-set: base wraps, count limits, priority over the instruction" =
  let cfg = { H.default_cfg with side_base = 6; side_count = 3 } in
  (* pins 6, 7, 0 get side bits 0, 1, 2 *)
  ignore (show ~cfg [ A.set_pins ~mask:0xFF 0x00 ~side:0b101; A.halt () ] : H.t);
  ignore (show ~cfg [ A.set_pins ~mask:0xFF 0xFF ~side:0b000; A.halt () ] : H.t);
  (* no side-set bit: no change from side-set *)
  ignore (show ~cfg [ A.set_pins ~mask:0xFF 0xFF; A.halt () ] : H.t);
  (* SIDE_COUNT = 1: only pin 6 takes a side value, bits above are ignored *)
  ignore
    (show
       ~cfg:{ cfg with side_count = 1 }
       [ A.set_pins ~mask:0xFF 0x00 ~side:0b110; A.halt () ]
     : H.t);
  (* SIDE_COUNT = 0: side-set does nothing *)
  ignore
    (show ~cfg:{ cfg with side_count = 0 } [ A.nop ~side:0b111 (); A.halt () ] : H.t);
  (* HALT applies its side-set too *)
  ignore (show ~cfg [ A.halt ~side:0b010 () ] : H.t);
  [%expect
    {|
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=41 oe=00
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=3e oe=00
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=ff oe=00
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    HALTED pc=0 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=80 oe=00
    |}]
;;

let push_words words t = List.iter words ~f:(fun w -> H.tx_push t ~engine:0 w)

let%expect_test "OUT, shifting right, every destination but lane and pc" =
  let cfg = { H.default_cfg with out_right = true; out_base = 6 } in
  ignore
    (show
       ~cfg
       ~pre:(push_words [ 0x89ABCDEF ])
       [ A.pull ()
       ; A.out out_pins 4 (* F: pins 6 7 0 1 high *)
       ; A.out out_x 8 (* DE *)
       ; A.out out_y 12 (* ABC *)
       ; A.out out_pindirs 4 (* 9: pins 6 and 1 *)
       ; A.out out_null 2 (* 8 -> 2 left *)
       ; A.out out_isr 3 (* 2 bits left, shifts 3: b = 2 *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=7 x=00de y=0abc osr=00000000/0 isr=00000002/3 z=0 c=0 t=0 sp=0 lsel=0 out=c3 oe=42 |}]
;;

let%expect_test "OUT, shifting left, n = 32 and n above 8 on pins" =
  let cfg = { H.default_cfg with out_right = false } in
  ignore
    (show
       ~cfg
       ~pre:(push_words [ 0x89ABCDEF; 0x12345678 ])
       [ A.pull ()
       ; A.out out_x 4 (* 8 *)
       ; A.out out_y 16 (* 9ABC *)
       ; A.out out_isr 32 (* DEF00000 *)
       ; A.pull ()
       ; A.out out_pins 12 (* b = 0x123, pins take b[7:0] = 0x23 *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=6 x=0008 y=9abc osr=45678000/20 isr=def00000/32 z=0 c=0 t=0 sp=0 lsel=0 out=23 oe=00 |}]
;;

let%expect_test "OUT pc jumps; PULL_BITS 8 and 16 align left" =
  ignore
    (show
       ~cfg:{ H.default_cfg with pull_bits = 8 }
       ~pre:(push_words [ 0x00000005; 0x0000ABCD ])
       [ A.pull () (* OSR = 05000000, 8 bits *)
       ; A.out out_pc 8 (* jump to 5 *)
       ; A.set_x 0xDEAD
       ; A.halt ()
       ; A.halt ()
       ; A.pull ()
       ; A.halt ()
       ]
     : H.t);
  ignore
    (show
       ~cfg:{ H.default_cfg with pull_bits = 16 }
       ~pre:(push_words [ 0x0000ABCD ])
       [ A.pull (); A.halt () ]
     : H.t);
  [%expect
    {|
    HALTED pc=6 x=0000 y=0000 osr=cd000000/8 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    HALTED pc=1 x=0000 y=0000 osr=abcd0000/16 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "IN, shifting left, from x, y, null and rotated pins" =
  let cfg = { H.default_cfg with in_base = 7 } in
  let pre t = H.set_pins_in t ~engine:0 0b1000_0001 in
  ignore
    (show
       ~cfg
       ~pre
       [ A.set_x 0x5
       ; A.in_ in_x 4
       ; A.set_y 0xA
       ; A.in_ in_y 4
       ; A.in_ in_null 8
       ; A.in_ in_pins 2 (* bit 0 = pin 7, bit 1 = pin 0 *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=6 x=0005 y=000a osr=00000000/0 isr=00016803/18 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "IN, shifting right, from osr; isr_bits saturates" =
  let cfg = { H.default_cfg with in_right = true } in
  ignore
    (show
       ~cfg
       ~pre:(push_words [ 0xCAFEF00D ])
       [ A.set_x 0x5
       ; A.in_ in_x 4 (* 50000000 *)
       ; A.set_y 0xA
       ; A.in_ in_y 4 (* A5000000 *)
       ; A.in_ in_null 16 (* 0000A500 *)
       ; A.pull ()
       ; A.in_ in_osr 8 (* 0D0000A5, 32 bits *)
       ; A.in_ in_null 4 (* still 32 bits *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=8 x=0005 y=000a osr=cafef00d/32 isr=00d0000a/32 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "IN cycles and MOV cycles read the slot clock" =
  let t =
    H.run [ A.in_ in_cycles 32; A.mov mov_dst_x mov_src_cycles; A.halt () ]
  in
  let issues = H.issues t ~engine:0 in
  List.iter issues ~f:(fun (c, pc) -> printf "pc %d at clock %d\n" pc c);
  let c = H.ctx t 0 in
  printf "isr=%d x=%d\n" c.isr c.x;
  [%expect
    {|
    pc 0 at clock 12
    pc 1 at clock 16
    pc 2 at clock 20
    isr=12 x=16
    |}]
;;

let%expect_test "MOV: every destination, source and operation" =
  let status_pre t =
    H.set_pins_in t ~engine:0 0x96;
    H.tx_push t ~engine:0 0x11112222
  in
  ignore
    (show
       ~pre:status_pre
       [ A.mov ~op:mov_op_invert mov_dst_x mov_src_null (* x = FFFF *)
       ; A.set_y 0x0001
       ; A.mov ~op:mov_op_reverse mov_dst_y mov_src_y (* y = 8000 *)
       ; A.mov mov_dst_pins mov_src_pins (* out = 96 *)
       ; A.mov ~op:mov_op_reverse mov_dst_pindirs mov_src_pins (* oe = 69 *)
       ; A.mov mov_dst_osr mov_src_x (* osr = 0000FFFF, 32 bits *)
       ; A.mov ~op:mov_op_invert mov_dst_isr mov_src_osr (* isr = FFFF0000, 0 bits *)
       ; A.mov mov_dst_tmo mov_src_y
       ; A.mov mov_dst_lsel mov_src_x (* lsel = 1 *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=9 x=ffff y=8000 osr=0000ffff/32 isr=ffff0000/0 z=0 c=0 t=0 sp=0 lsel=1 out=96 oe=69 |}]
;;

let%expect_test "MOV status, lane status, pc and tmo" =
  let pre t =
    H.set t.H.i.lane1.status 0x5A;
    H.tx_push t ~engine:0 1
  in
  let t =
    show
      ~pre
      [ A.evt evt_sig 0xC3
      ; A.alu op_cmp ~dst_y:false (Imm 0) (* z = 1, c = 1 *)
      ; A.mov mov_dst_x mov_src_status
      ; A.mov mov_dst_tmo mov_src_x
      ; A.lane lane_sel 1
      ; A.mov mov_dst_y mov_src_lane
      ; A.set_x 0x240
      ; A.mov ~op:mov_op_reverse mov_dst_pc mov_src_x (* reversed over 10 bits: 9 *)
      ; A.halt ()
      ; A.halt ()
      ]
  in
  printf "tmo=%04x\n" (H.ctx t 0).tmo;
  [%expect
    {|
    HALTED pc=9 x=0240 y=005a osr=00000000/0 isr=00000000/0 z=1 c=1 t=0 sp=0 lsel=1 out=00 oe=00
    tmo=c30b
    |}]
;;
