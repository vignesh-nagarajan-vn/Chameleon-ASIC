(* Host SPI target (docs/host-interface.md section 2), driven by a bit-banged
   mode 0 host at 5 MHz (6 clocks per SCK half period) against a fake
   register bus that answers each read 3 clocks later with 0xC0DE0000 + addr. *)

open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Host_spi.I) (Host_spi.O)

type t =
  { sim : (Bits.t ref Host_spi.I.t, Bits.t ref Host_spi.O.t) Cyclesim.t
  ; i : Bits.t ref Host_spi.I.t
  ; o : Bits.t ref Host_spi.O.t (* before the edge *)
  ; mutable clock : int
  ; mutable pending : (int * int) list (* due clock, addr *)
  ; mutable log : string list
  }

let set r v = r := Bits.of_int ~width:(Bits.width !r) v
let get r = Bits.to_int !r

let cycle t =
  (match List.find t.pending ~f:(fun (due, _) -> due = t.clock) with
   | Some (_, a) ->
     set t.i.rvalid 1;
     set t.i.rdata (0xC0DE0000 + a)
   | None -> set t.i.rvalid 0);
  Cyclesim.cycle t.sim;
  if get t.o.wr = 1
  then t.log <- sprintf "wr %04x %08x" (get t.o.addr) (get t.o.wdata) :: t.log;
  if get t.o.rd = 1
  then (
    t.log <- sprintf "rd %04x" (get t.o.addr) :: t.log;
    t.pending <- (t.clock + 3, get t.o.addr) :: t.pending);
  t.clock <- t.clock + 1
;;

let cycles t n =
  for _ = 1 to n do
    cycle t
  done
;;

let create () =
  let sim = Sim.create Host_spi.create in
  let t =
    { sim
    ; i = Cyclesim.inputs sim
    ; o = Cyclesim.outputs ~clock_edge:Before sim
    ; clock = 0
    ; pending = []
    ; log = []
    }
  in
  set t.i.cs_n 1;
  t.i.clear := Bits.vdd;
  Cyclesim.reset sim;
  t.i.clear := Bits.gnd;
  cycles t 4;
  t
;;

let half = 6

(* One frame. Sends [bytes] then [extra] zero bytes, and returns every byte
   seen on MISO, sampled in the clock SCK rises. [cut] raises CS_N after
   that many bits instead. *)
let frame ?cut ?(extra = 0) t bytes =
  let bits =
    List.concat_map (bytes @ List.init extra ~f:(fun _ -> 0)) ~f:(fun b ->
      List.init 8 ~f:(fun k -> (b lsr (7 - k)) land 1))
  in
  let bits = match cut with Some n -> List.take bits n | None -> bits in
  set t.i.cs_n 0;
  cycles t half;
  let got =
    List.map bits ~f:(fun b ->
      set t.i.mosi b;
      cycles t half;
      set t.i.sck 1;
      let m = get t.o.miso in
      cycles t half;
      set t.i.sck 0;
      m)
  in
  cycles t half;
  set t.i.cs_n 1;
  cycles t (2 * half);
  let rec bytes_of = function
    | [] -> []
    | l ->
      let b, rest = List.split_n l 8 in
      List.fold b ~init:0 ~f:(fun a x -> (a lsl 1) lor x) :: bytes_of rest
  in
  bytes_of got
;;

let words bytes =
  let rec go = function
    | a :: b :: c :: d :: rest -> ((a lsl 24) lor (b lsl 16) lor (c lsl 8) lor d) :: go rest
    | _ -> []
  in
  go bytes
;;

let be32 w = [ (w lsr 24) land 0xFF; (w lsr 16) land 0xFF; (w lsr 8) land 0xFF; w land 0xFF ]

let print_log t =
  List.iter (List.rev t.log) ~f:print_endline;
  t.log <- []
;;

let%expect_test "write burst auto-increments" =
  let t = create () in
  ignore (frame t ([ 0x01; 0x00; 0x05 ] @ be32 0x11223344 @ be32 0xA5A5_0001) : int list);
  print_log t;
  [%expect {|
    wr 0005 11223344
    wr 0006 a5a50001
    |}]
;;

let%expect_test "FIFO ports keep their address" =
  let t = create () in
  (* engine 1 TX_FIFO: 0x1000 + 0x40 + 0x20 *)
  ignore (frame t ([ 0x01; 0x10; 0x60 ] @ be32 1 @ be32 2) : int list);
  (* engine 3 RX_FIFO, read twice *)
  let r = frame t [ 0x02; 0x10; 0xE1 ] ~extra:9 in
  print_log t;
  List.iter (words (List.drop r 4)) ~f:(printf "%08x\n");
  [%expect {|
    wr 1060 00000001
    wr 1060 00000002
    rd 10e1
    rd 10e1
    rd 10e1
    c0de10e1
    c0de10e1
    |}]
;;

let%expect_test "read burst: MISO carries each word after the turnaround" =
  let t = create () in
  let r = frame t [ 0x02; 0x01; 0x00 ] ~extra:9 in
  print_log t;
  printf "header and turnaround on MISO: %s\n"
    (List.take r 4 |> List.map ~f:(sprintf "%02x") |> String.concat ~sep:" ");
  List.iter (words (List.drop r 4)) ~f:(printf "%08x\n");
  [%expect {|
    rd 0100
    rd 0101
    rd 0102
    header and turnaround on MISO: 00 00 00 00
    c0de0100
    c0de0101
    |}]
;;

let%expect_test "unknown commands are ignored; CS_N high drops a partial word" =
  let t = create () in
  ignore (frame t ([ 0x7F; 0x00; 0x05 ] @ be32 0xFFFF_FFFF) : int list);
  ignore (frame t ~cut:(24 + 31) ([ 0x01; 0x00; 0x09 ] @ be32 0x1234_5678) : int list);
  ignore (frame t ([ 0x01; 0x00; 0x0A ] @ be32 0xCAFE_F00D) : int list);
  print_log t;
  [%expect {| wr 000a cafef00d |}]
;;
