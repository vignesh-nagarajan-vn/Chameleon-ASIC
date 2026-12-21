(* LD and ST (ISA v1.4, isa.md section 4.7). Expected values were worked out
   by hand from the spec before the first run; the comments show the working. *)

open! Core
open! Hardcaml
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

let data = [ 0xDEAD_BEEF; 0x1234_5678; 0xCAFE_F00D; 0x0000_0007 ]

let show ?cfg ?(pre = fun _ -> ()) prog =
  let t = H.run ?cfg ~pre:(fun t -> H.load t ~addr:0x100 data; pre t) prog in
  H.print_regs t 0;
  t
;;

let%expect_test "LD into every register, absolute and indexed" =
  ignore
    (show
       [ A.ld mem_x 0x100 (* x = beef *)
       ; A.set_y 0x0F2
       ; A.ld ~base:base_y mem_osr 0x10 (* 0x102: osr = cafef00d, 32 bits *)
       ; A.ld ~base:base_y mem_isr 0x0F (* 0x101: isr = 12345678, 32 bits *)
       ; A.ld mem_xy 0x101 (* x = 5678, y = 1234 *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=5 x=5678 y=1234 osr=cafef00d/32 isr=12345678/32 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "inc, address wrap, and a loaded value wins over inc" =
  let t =
    show
      [ A.set_x 0x3FF
      ; (* (0x3FF + 0x101) mod 1024 = 0x100: y = beef, x = 0x400 *)
        A.ld ~base:base_x ~inc:true mem_y 0x101
      ; (* x = 0x400 is address 0: word 0 is set x 0x3FF, so x = 03ff, not 0401 *)
        A.ld ~base:base_x ~inc:true mem_x 0
      ; A.set_y 0xFFFF
      ; (* (0xFFFF + 0x200) mod 1024 = 0x1FF; y wraps to 0 *)
        A.st ~base:base_y ~inc:true mem_x 0x200
      ; A.halt ()
      ]
  in
  printf "mem[0x1ff] = %08x\n" (H.read_word t ~addr:0x1FF);
  [%expect
    {|
    HALTED pc=5 x=03ff y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    mem[0x1ff] = 000003ff
    |}]
;;

let%expect_test "ST from every source; ST changes no register" =
  let cfg = { H.default_cfg with in_base = 2 } in
  let st_cycles_issue = ref (-1) in
  let t =
    show
      ~cfg
      ~pre:(fun t -> H.set_pins_in t ~engine:0 0xB4)
      [ A.set_x 0x1234
      ; A.set_y 0xABCD
      ; A.st mem_x 0x200
      ; A.st mem_y 0x201
      ; A.st mem_xy 0x202 (* abcd1234 *)
      ; A.mov mov_dst_osr mov_src_x (* osr = 1234, 32 bits *)
      ; A.mov mov_dst_isr mov_src_y (* isr = abcd, 0 bits *)
      ; A.st mem_osr 0x203
      ; A.st mem_isr 0x204
      ; A.st st_pins 0x205 (* 0xB4 rotated right by 2 = 0x2D *)
      ; A.st st_cycles 0x206 (* the clock of its issue tick *)
      ; A.halt ()
      ]
  in
  List.iter (H.issues t ~engine:0) ~f:(fun (c, pc) -> if pc = 10 then st_cycles_issue := c);
  for a = 0x200 to 0x205 do
    printf "mem[%x] = %08x\n" a (H.read_word t ~addr:a)
  done;
  printf "cycles word = issue clock: %b\n" (H.read_word t ~addr:0x206 = !st_cycles_issue);
  [%expect
    {|
    HALTED pc=11 x=1234 y=abcd osr=00001234/32 isr=0000abcd/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    mem[200] = 00001234
    mem[201] = 0000abcd
    mem[202] = abcd1234
    mem[203] = 00001234
    mem[204] = 0000abcd
    mem[205] = 0000002d
    cycles word = issue clock: true
    |}]
;;

let%expect_test "LD pc is a jump table and does not wrap" =
  let cfg = { H.default_cfg with wrap_bottom = 0; wrap_top = 1 } in
  ignore
    (show
       ~cfg
       ~pre:(fun t -> H.load t ~addr:0x100 [ 3; 5 ])
       [ A.set_x 1
       ; A.ld ~base:base_x ld_pc 0x100 (* pc = mem[0x101] = 5, not WRAP_BOTTOM *)
       ; A.halt ()
       ; A.set_y 0xBAD
       ; A.halt ()
       ; A.set_y 0x600D
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=6 x=0001 y=600d osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "ST is seen by the next fetch and the next LD (self-modifying code)" =
  ignore
    (show
       [ A.set_x 0x0077
       ; A.set_y 0x2803
       ; A.st mem_xy 3 (* word 3 becomes 0x28030077: set y, 0x77 *)
       ; A.halt () (* replaced before it is fetched *)
       ; A.set_x 0x5A5A
       ; A.st mem_x 0x300
       ; A.ld mem_osr 0x300 (* osr = 00005a5a *)
       ; A.halt ()
       ]
     : H.t);
  [%expect {| HALTED pc=7 x=5a5a y=0077 osr=00005a5a/32 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

(* Clocks of the engine's ticks, from the trace: i issue, r retire, - other. *)
let tick_marks t ~engine =
  H.events t ~engine
  |> List.map ~f:(fun (e : H.event) ->
    sprintf
      "%d:pc%d%s"
      e.clock
      e.pc
      (match e.issue, e.retire with
       | true, true -> "ir"
       | true, false -> "i"
       | false, true -> "r"
       | false, false -> "-"))
  |> String.concat ~sep:" "
;;

let%expect_test "two ticks each; side-set and STATUS stalled between them" =
  let prog =
    [ A.nop ()
    ; A.ld ~side:1 mem_x 0x100
    ; A.st ~delay:2 mem_x 0x101
    ; A.nop ()
    ; A.halt ()
    ]
  in
  let run cfg =
    let stalled = Buffer.create 64 in
    let t =
      H.setup ~cfg ~pre:(fun t -> H.load t ~addr:0x100 data) prog
    in
    t.hook
    <- (fun t ->
         if t.clock % 4 = 0
         then Buffer.add_char stalled (if (H.ctx t 0).stalled = 1 then 'S' else '.'));
    H.run_until t ~max:8 ~f:(fun t -> H.state t 0 = state_running);
    H.run_until_stopped t ~engine:0 ~max:200;
    let first = (List.hd_exn (H.events t ~engine:0)).clock in
    printf "%s\n" (tick_marks t ~engine:0);
    printf "first tick at %d; side pin set from %d\n" first
      (H.pin_history t ~engine:0 ~from:0 ~until:t.clock
       |> List.findi ~f:(fun _ p -> p land 1 = 1)
       |> Option.value_exn
       |> fst);
    printf "stalled at slot clocks: %s\n" (Buffer.contents stalled)
  in
  let cfg = { H.default_cfg with side_count = 1 } in
  (* DIV 1, a tick every 4 clocks. LD issues at 24 and retires at 28. ST
     issues at 32 and retires at 36, then 2 delay ticks (40, 44, pc already
     advanced): the nop issues at 48 = 32 + 4 * (2 + 2). The side pin is
     written in the LD's issue clock 24 and shows from 25. Sampled at each
     slot clock of engine 0 from clock 16, STATUS shows stalled in 28 and 36:
     the clock after each issue, before the completion tick runs. *)
  run cfg;
  (* DIV 2, a tick every 8 clocks: the same pattern at twice the spacing.
     The non-tick slot between the two ticks also shows stalled. *)
  run { cfg with div = 0x200 };
  [%expect
    {|
    20:pc0ir 24:pc1i 28:pc1r 32:pc2i 36:pc2r 40:pc3- 44:pc3- 48:pc3ir 52:pc4ir
    first tick at 20; side pin set from 25
    stalled at slot clocks: ...S.S....
    20:pc0ir 28:pc1i 36:pc1r 44:pc2i 52:pc2r 60:pc3- 68:pc3- 76:pc3ir 84:pc4ir
    first tick at 20; side pin set from 29
    stalled at slot clocks: ....SS..SS........
    |}]
;;

(* Runs [f] in the clock after engine [engine] issues the instruction at
   [pc], once. Set from a hook, so it can drive inputs in that clock. *)
let after_issue t ~engine ~pc f =
  let fired = ref false in
  let prev = t.H.hook in
  t.hook
  <- (fun t ->
       prev t;
       match t.trace with
       | (e : H.event) :: _
         when (not !fired) && e.engine = engine && e.pc = pc && e.issue
              && e.clock = t.clock - 1 ->
         fired := true;
         f t
       | _ -> ())
;;

let clear_after_one_clock t (r : Bits.t ref) =
  let prev = t.H.hook in
  t.hook <- (fun t -> prev t; if Bits.to_int !r <> 0 then H.set r 0)
;;

let%expect_test "a stop between the ticks holds the LD word; resume completes" =
  let t = H.setup ~pre:(fun t -> H.load t ~addr:0x100 data) [ A.nop (); A.ld mem_x 0x100; A.halt () ] in
  (* stop pulsed in the clock after the issue: acts at the completion slot *)
  clear_after_one_clock t t.i.stop;
  after_issue t ~engine:0 ~pc:1 (fun t -> H.set t.i.stop 1);
  H.run_until t ~max:8 ~f:(fun t -> H.state t 0 = state_running);
  H.run_until t ~max:100 ~f:(fun t -> H.state t 0 = state_stopped);
  let c = H.ctx t 0 in
  printf "%s pc=%d stalled=%d x=%04x\n" (H.state_name c.state) c.pc c.stalled c.x;
  (* The engine is stopped, so the host can overwrite the word. *)
  H.write_word t ~addr:0x100 0x1111_2222;
  H.pulse t t.i.resume 1;
  H.run_until t ~max:8 ~f:(fun t -> H.state t 0 = state_running);
  H.run_until_stopped t ~engine:0 ~max:100;
  H.print_regs t 0;
  (* x = beef: the word read in clock s + 2, not the new 2222 *)
  [%expect
    {|
    STOPPED pc=1 stalled=1 x=0000
    HALTED pc=2 x=beef y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "a start between the ticks abandons the completion" =
  let t = H.setup ~pre:(fun t -> H.load t ~addr:0x100 data) [ A.ld mem_x 0x100; A.halt () ] in
  H.run_until t ~max:8 ~f:(fun t -> H.state t 0 = state_running);
  (* ENTRY is read only at a start: point it at the HALT for the restart. *)
  H.configure t ~engine:0 { H.default_cfg with entry = 1 };
  clear_after_one_clock t t.i.start;
  after_issue t ~engine:0 ~pc:0 (fun t -> H.set t.i.start 1);
  H.run_until t ~max:100 ~f:(fun t -> H.state t 0 = state_halted);
  H.print_regs t 0;
  (* x stays 0 and the HALT at 1 runs as fetched, not as the LD *)
  [%expect {| HALTED pc=1 x=0000 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "a pending stop does not give the host the data access clock" =
  (* Engines 1 to 3 spin, so the only free port clocks are engine 0's. *)
  let spin = [ A.jmp 0x40 ] in
  let t = H.create () in
  H.load t ~addr:0x40 spin;
  H.load t [ A.set_x 0x1357; A.st mem_x 0x200; A.halt () ];
  for e = 1 to 3 do
    H.configure t ~engine:e { H.default_cfg with entry = 0x40 }
  done;
  H.configure t ~engine:0 H.default_cfg;
  H.start t [ 1; 2; 3 ];
  H.start t [ 0 ];
  let issue = ref 0 in
  let ack = ref 0 in
  clear_after_one_clock t t.i.stop;
  after_issue t ~engine:0 ~pc:1 (fun t ->
    (* In clock s + 1: stop engine 0 and ask for a host write. The stop is
       pending in clock s + 2, but the ST owns that clock. *)
    issue := t.clock - 1;
    H.set t.i.stop 1;
    H.set t.i.pm_we 1;
    H.set t.i.pm_addr 0x201;
    H.set t.i.pm_data 0x2468);
  let prev = t.hook in
  t.hook <- (fun t -> prev t);
  H.run_until t ~max:200 ~f:(fun t ->
    if Bits.to_int !(t.ob.core.pm_ack) = 1 && !ack = 0
    then (
      ack := t.clock - 1;
      H.set t.i.pm_we 0);
    !ack > 0);
  printf "host write granted at s + %d\n" (!ack - !issue);
  H.pulse t t.i.stop 0b1110;
  H.cycles t 8;
  printf "mem[200] = %08x, mem[201] = %08x\n" (H.read_word t ~addr:0x200) (H.read_word t ~addr:0x201);
  (* s + 6: engine 0's next fetch clock, once its stop has acted at s + 4 *)
  [%expect
    {|
    host write granted at s + 6
    mem[200] = 00001357, mem[201] = 00002468
    |}]
;;

let%expect_test "an engine's LD and ST never delay another engine" =
  let watched = [ A.set_x 6; A.jmp ~cond:cond_x_dec 1; A.out out_pins 1; A.halt () ] in
  let issues other =
    let t = H.create () in
    H.load t watched;
    H.load t ~addr:0x40 other;
    H.load t ~addr:0x100 data;
    H.configure t ~engine:0 H.default_cfg;
    H.configure t ~engine:1 { H.default_cfg with entry = 0x40 };
    H.start t [ 0; 1 ];
    H.cycles t 4;
    H.run_until_stopped t ~engine:0 ~max:400;
    H.issues t ~engine:0
  in
  let quiet = issues [ A.nop (); A.jmp 0x40 ] in
  let busy =
    issues [ A.ld mem_osr 0x100; A.st ~base:base_x ~inc:true mem_osr 0x200; A.jmp 0x40 ]
  in
  printf "engine 0 issues: %d, same clocks either way: %b\n" (List.length quiet)
    (List.equal (fun (a, b) (c, d) -> a = c && b = d) quiet busy);
  [%expect {| engine 0 issues: 10, same clocks either way: true |}]
;;

let%expect_test "a mailbox in memory between two engines" =
  let t = H.create () in
  H.load t [ A.wait ~pol:true wait_flag 0; A.ld mem_y 0x300; A.halt () ];
  H.load t ~addr:0x40 [ A.set_x 0x4242; A.st mem_x 0x300; A.evt evt_sig 1; A.halt () ];
  H.configure t ~engine:0 H.default_cfg;
  H.configure t ~engine:1 { H.default_cfg with entry = 0x40 };
  H.start t [ 0; 1 ];
  H.cycles t 4;
  H.run_until_stopped t ~engine:0 ~max:400;
  H.print_regs t 0;
  [%expect {| HALTED pc=2 x=0000 y=4242 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00 |}]
;;

let%expect_test "reserved LD and ST encodings halt with ILLEGAL and change nothing" =
  (* x = 0x55, so base x with offset 0x1AB is address 0x200 *)
  let reserved =
    [ "ld reg 6", A.ld ~side:1 ~base:base_x ~inc:true 6 0x1AB
    ; "ld reg 7", A.ld ~side:1 ~base:base_x ~inc:true 7 0x1AB
    ; "ld base 3", A.ld ~side:1 ~base:3 ~inc:true mem_y 0x200
    ; "st reg 7", A.st ~side:1 ~base:base_x ~inc:true 7 0x1AB
    ; "st base 3", A.st ~side:1 ~base:3 ~inc:true mem_y 0x200
    ]
  in
  let cfg = { H.default_cfg with side_count = 1 } in
  List.iter reserved ~f:(fun (name, word) ->
    let t =
      H.run ~cfg ~pre:(fun t -> H.write_word t ~addr:0x200 0xAAAA) [ A.set_x 0x55; word; A.halt () ]
    in
    let c = H.ctx t 0 in
    printf
      "%-10s %s pc=%d x=%04x y=%04x out=%02x mem[200]=%04x\n"
      name
      (H.state_name c.state)
      c.pc
      c.x
      c.y
      c.pins_out
      (H.read_word t ~addr:0x200));
  [%expect
    {|
    ld reg 6   ILLEGAL pc=1 x=0055 y=0000 out=00 mem[200]=aaaa
    ld reg 7   ILLEGAL pc=1 x=0055 y=0000 out=00 mem[200]=aaaa
    ld base 3  ILLEGAL pc=1 x=0055 y=0000 out=00 mem[200]=aaaa
    st reg 7   ILLEGAL pc=1 x=0055 y=0000 out=00 mem[200]=aaaa
    st base 3  ILLEGAL pc=1 x=0055 y=0000 out=00 mem[200]=aaaa
    |}]
;;
