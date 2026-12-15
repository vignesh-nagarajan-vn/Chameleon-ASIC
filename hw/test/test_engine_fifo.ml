(* FIFO depth (decision D-20: 2 entries of 32 bits) as seen by the host and
   by an engine. Expected values worked out by hand from isa.md 4.1, 4.2 and
   architecture.md section 3.1. *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

let%expect_test "TX FIFO: full after 2 host pushes, a third push is ignored" =
  let full t = H.geti t.H.o.core.tx_full land 1 in
  let t =
    H.setup
      ~pre:(fun t ->
        List.iter [ 0x11; 0x22; 0x33 ] ~f:(fun w ->
          H.tx_push t ~engine:0 w;
          printf "pushed %02x, tx_full=%d\n" w (full t)))
      [ A.pull ~block:false ()
      ; A.mov mov_dst_x mov_src_osr
      ; A.pull ~block:false ()
      ; A.mov mov_dst_y mov_src_osr
      ; A.pull ~block:false () (* empty: osr_bits = 0, OSR unchanged *)
      ; A.halt ()
      ]
  in
  H.run_until t ~max:8 ~f:(fun t -> H.state t 0 = state_running);
  H.run_until_stopped t ~engine:0 ~max:200;
  H.print_regs t 0;
  [%expect
    {|
    pushed 11, tx_full=0
    pushed 22, tx_full=1
    pushed 33, tx_full=1
    HALTED pc=5 x=0011 y=0022 osr=00000022/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    |}]
;;

let%expect_test "RX FIFO: rxf after 2 pushes, a third noblock push overflows" =
  let t =
    H.run
      [ A.set_x 0x11
      ; A.in_ in_x 16
      ; A.push ()
      ; A.jmp ~cond:cond_rxf 8 (* 1 entry: not full *)
      ; A.set_x 0x22
      ; A.in_ in_x 16
      ; A.push ()
      ; A.jmp ~cond:cond_rxf 9 (* 2 entries: full *)
      ; A.halt ()
      ; A.set_x 0x33
      ; A.in_ in_x 16
      ; A.push ~block:false () (* full: dropped, ISR cleared, overflow *)
      ; A.halt ()
      ]
  in
  H.print_regs t 0;
  printf "rx_overflow=%d\n" (H.geti t.o.core.rx_overflow land 1);
  let pops = List.init 3 ~f:(fun _ -> ()) in
  List.iter pops ~f:(fun () ->
    match H.rx_pop t ~engine:0 with
    | Some w -> printf "pop %08x\n" w
    | None -> print_endline "pop: empty");
  [%expect
    {|
    HALTED pc=12 x=0033 y=0000 osr=00000000/0 isr=00000000/0 z=0 c=0 t=0 sp=0 lsel=0 out=00 oe=00
    rx_overflow=1
    pop 00000011
    pop 00000022
    pop: empty
    |}]
;;
