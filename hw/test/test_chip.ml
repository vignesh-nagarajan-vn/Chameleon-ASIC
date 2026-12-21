(* Chip core wiring: SPI frames on the Tiny Tapeout pins reach the register
   map and the engine block (behavioral program memory). The cocotb tests in
   test/test.py run the same chip with the SRAM macro model. *)

open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Chip.I) (Chip.O)

let set r v = r := Bits.of_int ~width:(Bits.width !r) v
let get r = Bits.to_int !r

type t =
  { sim : (Bits.t ref Chip.I.t, Bits.t ref Chip.O.t) Cyclesim.t
  ; i : Bits.t ref Chip.I.t
  ; o : Bits.t ref Chip.O.t
  ; mutable ui : int
  }

let create () =
  let sim = Sim.create (Chip.create ~memory:Behavioral) in
  let t = { sim; i = Cyclesim.inputs sim; o = Cyclesim.outputs ~clock_edge:Before sim; ui = 0x80 } in
  set t.i.ui_in t.ui;
  set t.i.rst_n 0;
  for _ = 1 to 4 do
    Cyclesim.cycle sim
  done;
  (* Cyclesim applies an asynchronous reset only through this call. *)
  Cyclesim.reset sim;
  set t.i.rst_n 1;
  for _ = 1 to 8 do
    Cyclesim.cycle sim
  done;
  t
;;

let pin t k v =
  t.ui <- (if v = 1 then t.ui lor (1 lsl k) else t.ui land lnot (1 lsl k));
  set t.i.ui_in t.ui
;;

let half = 6

let cycles t n =
  for _ = 1 to n do
    Cyclesim.cycle t.sim
  done
;;

(* One SPI frame on ui_in[7:5]; returns the bytes seen on uo_out[7]. *)
let frame t bytes =
  pin t 7 0;
  cycles t half;
  (* Explicit loops: Base's List.init does not promise to call its function
     in order. *)
  let got = Queue.create () in
  List.iter bytes ~f:(fun b ->
    for k = 0 to 7 do
      pin t 5 ((b lsr (7 - k)) land 1);
      cycles t half;
      pin t 6 1;
      Queue.enqueue got ((get t.o.uo_out lsr 7) land 1);
      cycles t half;
      pin t 6 0
    done);
  let got = Queue.to_list got in
  cycles t half;
  pin t 7 1;
  cycles t (2 * half);
  let rec bytes_of = function
    | [] -> []
    | l ->
      let b, rest = List.split_n l 8 in
      List.fold b ~init:0 ~f:(fun a x -> (a lsl 1) lor x) :: bytes_of rest
  in
  bytes_of got
;;

let be32 w = List.init 4 ~f:(fun k -> (w lsr (24 - (8 * k))) land 0xFF)
let hi a = (a lsr 8) land 0xFF
let lo a = a land 0xFF
let write t a ws = ignore (frame t ([ 0x01; hi a; lo a ] @ List.concat_map ws ~f:be32) : int list)

let read t a n =
  let r = frame t ([ 0x02; hi a; lo a; 0 ] @ List.init (4 * n) ~f:(fun _ -> 0)) in
  let rec go = function
    | a :: b :: c :: d :: rest -> ((a lsl 24) lor (b lsl 16) lor (c lsl 8) lor d) :: go rest
    | _ -> []
  in
  go (List.drop r 4)
;;

let%expect_test "ID, program memory and FIFO status over SPI" =
  let t = create () in
  printf "ID %08x\n" (List.hd_exn (read t 0x1400 1));
  write t 0x0040 [ 0x1111_2222; 0x3333_4444 ];
  List.iter (read t 0x0040 2) ~f:(printf "pm %08x\n");
  write t 0x1020 [ 0xAB ];
  printf "FIFO_STATUS e0 %08x\n" (List.hd_exn (read t 0x1022 1));
  printf "HOST_IRQ %d\n" ((get t.o.uo_out lsr 6) land 1);
  [%expect {|
    ID 43480002
    pm 11112222
    pm 33334444
    FIFO_STATUS e0 00000021
    HOST_IRQ 0
    |}]
;;

let%expect_test "CRC preset B through LCFG8-LCFG12 of both lanes (v1.4)" =
  let module A = Asm in
  let open Isa in
  let t = create () in
  (* MODE stays 0, so no bit is fed: IN crc shows the selected preset's init,
     shifted down to the 16-bit width. *)
  let lane l off = 0x1200 + (0x80 * l) + off in
  write t (lane 0 2) [ 0x1111_0000 ];
  write t (lane 0 5) [ 16 ];
  write t (lane 0 9) [ 0x2222_0000 ];
  write t (lane 0 12) [ 16 ];
  write t (lane 1 9) [ 0x3333_0000 ];
  write t (lane 1 12) [ 16 ];
  (* reserved offsets: ignored *)
  write t (lane 0 13) [ 0xFFFF_FFFF ];
  write t (lane 0 7) [ 0xFFFF_FFFF ];
  write
    t
    0
    [ A.lane lane_crc_reset 0b110 (* RX, preset B *)
    ; A.in_ in_crc 16
    ; A.lane lane_crc_reset 0b010 (* RX, preset A *)
    ; A.in_ in_crc 16
    ; A.push ()
    ; A.lane lane_sel 1
    ; A.lane lane_crc_reset 0b110
    ; A.in_ in_crc 16
    ; A.push ()
    ; A.halt ()
    ];
  (* CFG3: OUT_RIGHT 1, IN_RIGHT 0, so the first IN ends in the high half *)
  write t 0x1003 [ 1 ];
  write t 0x1008 [ 1 ];
  cycles t 200;
  List.iter (read t 0x1021 2) ~f:(printf "RX %08x\n");
  [%expect {|
    RX 22221111
    RX 00003333
    |}]
;;
