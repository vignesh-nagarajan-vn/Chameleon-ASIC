(* Engine block ports for the host interface (architecture.md section 3.1):
   program memory reads, host flag writes (R12, R19), FIFO levels and
   CYCLES. Expected values worked out by hand. *)

open! Core
open Chameleon_hw
open Isa
module H = Harness
module A = Asm

let first_issue_after s = ((s + 4) / 4 * 4) + 4

(* Holds a program memory read of [addr] until acknowledged. Returns the ack
   clock and the data on [pm_rdata] in the next clock. *)
let read_word t ~addr ~max =
  H.set t.H.i.pm_re 1;
  H.set t.i.pm_addr addr;
  let rec go n =
    if n >= max
    then (
      H.set t.i.pm_re 0;
      None)
    else (
      let c = t.clock in
      H.cycle t;
      if H.geti t.ob.core.pm_ack = 1
      then (
        H.set t.i.pm_re 0;
        H.cycle t;
        Some (c, H.geti t.ob.core.pm_rdata))
      else go (n + 1))
  in
  go 0
;;

let%expect_test "program memory reads back what the host wrote" =
  let t = H.create () in
  H.load t ~addr:5 [ 0x1234_5678; 0xDEAD_BEEF; 0 ];
  List.iter [ 5; 6; 7 ] ~f:(fun addr ->
    match read_word t ~addr ~max:8 with
    | Some (_, w) -> printf "%d: %08x\n" addr w
    | None -> printf "%d: no ack\n" addr);
  [%expect {|
    5: 12345678
    6: deadbeef
    7: 00000000
    |}]
;;

let%expect_test "a read waits for a slot whose engine will not execute" =
  (* Engine 0 runs a tight loop, so its fetch owns the port in the clock
     before each of its slots (clocks 4k + 3). A read asked for in such a
     clock is granted one clock later. *)
  let t = H.setup [ A.jmp 0 ] in
  H.cycles t (11 - t.clock);
  List.iter [ 0; 1 ] ~f:(fun _ ->
    let asked = t.clock in
    match read_word t ~addr:0 ~max:8 with
    | Some (c, w) -> printf "asked %d, ack %d, word is jmp 0: %b\n" asked c (w = A.jmp 0)
    | None -> printf "asked %d, no ack\n" asked);
  [%expect {|
    asked 11, ack 12, word is jmp 0: true
    asked 14, ack 14, word is jmp 0: true
    |}]
;;

let%expect_test "no read or write while all four engines run" =
  let t = H.create () in
  H.load t [ A.jmp 0 ];
  for e = 0 to 3 do
    H.configure t ~engine:e H.default_cfg
  done;
  H.start t [ 0; 1; 2; 3 ];
  H.cycles t 8;
  (match read_word t ~addr:0 ~max:16 with
   | Some (c, _) -> printf "ack at %d\n" c
   | None -> print_endline "no ack in 16 clocks");
  [%expect {| no ack in 16 clocks |}]
;;

let%expect_test "host flag writes are visible from the next clock" =
  let t = H.create () in
  H.cycles t 2;
  H.set t.i.host_flag_set 0x81;
  H.cycle t;
  H.set t.i.host_flag_set 0;
  printf "after set: %02x\n" (H.flags t);
  H.set t.i.host_flag_clr 0x01;
  H.cycle t;
  H.set t.i.host_flag_clr 0;
  printf "after clear: %02x\n" (H.flags t);
  (* Set and clear of the same flag in one clock: set wins. *)
  H.set t.i.host_flag_set 0x02;
  H.set t.i.host_flag_clr 0x02;
  H.cycle t;
  H.set t.i.host_flag_set 0;
  H.set t.i.host_flag_clr 0;
  printf "set and clear together: %02x\n" (H.flags t);
  [%expect {|
    after set: 81
    after clear: 80
    set and clear together: 82
    |}]
;;

let race ~engine_action ~mask ~host =
  let t = H.create () in
  H.load t [ A.evt engine_action mask; A.halt () ];
  H.configure t ~engine:0 H.default_cfg;
  if engine_action = evt_clr then H.set t.i.host_flag_set mask;
  H.cycle t;
  H.set t.i.host_flag_set 0;
  let s = t.clock in
  H.start t [ 0 ];
  let issue = first_issue_after s in
  H.cycles t (issue - t.clock);
  (* The EVT executes in clock [issue]; the host writes in the same clock. *)
  (match host with
   | `Set -> H.set t.i.host_flag_set mask
   | `Clr -> H.set t.i.host_flag_clr mask);
  H.cycle t;
  H.set t.i.host_flag_set 0;
  H.set t.i.host_flag_clr 0;
  let traced = List.exists (H.events t ~engine:0) ~f:(fun e -> e.clock = issue && e.issue) in
  printf "evt issued at %d: %b, flags after: %02x\n" issue traced (H.flags t)
;;

let%expect_test "R12, R19: a set from either side wins over a clear in the same clock" =
  race ~engine_action:evt_clr ~mask:0x01 ~host:`Set;
  race ~engine_action:evt_sig ~mask:0x02 ~host:`Clr;
  [%expect {|
    evt issued at 12: true, flags after: 01
    evt issued at 12: true, flags after: 02
    |}]
;;

let%expect_test "FIFO levels and CYCLES" =
  let t = H.create () in
  let levels () =
    printf
      "tx %d rx %d\n"
      (H.geti (List.nth_exn t.o.core.tx_level 1))
      (H.geti (List.nth_exn t.o.core.rx_level 1))
  in
  levels ();
  H.tx_push t ~engine:1 0xA;
  levels ();
  H.tx_push t ~engine:1 0xB;
  levels ();
  H.tx_push t ~engine:1 0xC;
  levels ();
  H.pulse t t.i.fifo_clear 0x2;
  levels ();
  (* CYCLES reads c in clock c (R8); after the edge [o] shows the next clock. *)
  H.cycles t 3;
  printf "clock %d, cycles %d\n" t.clock (H.geti t.o.core.cycles);
  [%expect {|
    tx 0 rx 0
    tx 1 rx 0
    tx 2 rx 0
    tx 2 rx 0
    tx 0 rx 0
    clock 7, cycles 7
    |}]
;;
