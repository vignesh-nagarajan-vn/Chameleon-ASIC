(* Simulation helper for one lane (Chameleon_hw.Lane), driven directly
   without engines. Every helper that pulses a command spends one clock. The
   line outputs are recorded after every clock. *)

open! Core
open Hardcaml
module L = Chameleon_hw.Lane
module Sim = Cyclesim.With_interface (L.I) (L.O)

type t =
  { sim : Sim.t
  ; i : Bits.t ref L.I.t
  ; o : Bits.t ref L.O.t
  ; mutable clock : int (* clocks run so far *)
  ; trace : (int * int * int) Queue.t (* (p, n, oe) after each clock *)
  ; mutable ext : (int -> int * int) option (* external RX line per clock *)
  }

let geti r = Bits.to_int !r
let set r w v = r := Bits.of_int ~width:w v

let cycle t =
  (match t.ext with
   | Some f ->
     let p, n = f t.clock in
     set t.i.rx_p 1 p;
     set t.i.rx_n 1 n
   | None -> ());
  Cyclesim.cycle t.sim;
  t.clock <- t.clock + 1;
  Queue.enqueue t.trace (geti t.o.tx_p, geti t.o.tx_n, geti t.o.tx_oe)
;;

let cycles t n =
  for _ = 1 to n do
    cycle t
  done
;;

let create () =
  let sim = Sim.create L.create in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let t = { sim; i; o; clock = 0; trace = Queue.create (); ext = None } in
  set i.rx_p 1 1;
  set i.clear 1 1;
  Cyclesim.cycle sim;
  set i.clear 1 0;
  t
;;

let cfg t addr v =
  set t.i.cfg_we 1 1;
  set t.i.cfg_addr 4 addr;
  t.i.cfg_data := Bits.of_int64 ~width:32 (Int64.of_int v);
  cycle t;
  set t.i.cfg_we 1 0
;;

(* Pulse one command for one clock. *)
let pulse t f =
  f t.i.cmd;
  cycle t;
  Chameleon_hw.Engine.Lane_cmd.iter t.i.cmd ~f:(fun r -> r := Bits.zero (Bits.width !r))
;;

let mode t m = pulse t (fun c -> set c.mode_we 1 1; set c.mode 15 m)
let line t s = pulse t (fun c -> set c.line_we 1 1; set c.line 2 s)
let emit t = pulse t (fun c -> set c.crc_emit 1 1)
let crc_reset t which = pulse t (fun c -> set c.crc_reset 3 which)
let arm t = pulse t (fun c -> set c.rx_arm 1 1)

let status t = geti t.o.status.status
let st t b = (status t lsr b) land 1
let tx_room t = geti t.o.status.tx_room
let rx_count t = geti t.o.status.rx_count
let rx_data t = Bits.to_int64 !(t.o.status.rx_data) |> Int64.to_int_exn
let crc_read t = Bits.to_int64 !(t.o.status.crc) |> Int64.to_int_exn

(* Queue [n] bits (first in bit 0), waiting for room as OUT lane would. *)
let push t n data =
  while tx_room t < n do
    cycle t
  done;
  pulse t (fun c ->
    set c.tx_push 1 1;
    set c.tx_n 6 (if n = 32 then 32 else n);
    c.tx_data := Bits.of_int64 ~width:32 (Int64.of_int data))
;;

(* Queue a list of bits in order, in chunks of up to 8. *)
let push_bits t bits =
  List.chunks_of bits ~length:8
  |> List.iter ~f:(fun chunk ->
    let v = List.foldi chunk ~init:0 ~f:(fun k acc b -> acc lor (b lsl k)) in
    push t (List.length chunk) v)
;;

(* Take [n] received bits, waiting until they are there as IN lane would. *)
let take t n =
  let deadline = t.clock + 100_000 in
  while rx_count t < n && t.clock < deadline do
    cycle t
  done;
  if rx_count t < n then raise_s [%message "RX timeout" (n : int) (rx_count t : int)];
  let v = rx_data t land ((1 lsl n) - 1) in
  pulse t (fun c -> set c.rx_take 1 1; set c.rx_n 6 n);
  v
;;

(* In order: Base's List.init calls its function from the last index. *)
let take_bits t n =
  let q = Queue.create () in
  for _ = 1 to n do
    Queue.enqueue q (take t 1)
  done;
  Queue.to_list q
;;

let wait_status t b v =
  let deadline = t.clock + 100_000 in
  while st t b <> v && t.clock < deadline do
    cycle t
  done
;;

(* Byte list to bits, least significant bit first. *)
let lsb_bits bytes = List.concat_map bytes ~f:(fun x -> List.init 8 ~f:(fun k -> (x lsr k) land 1))
let msb_bits w v = List.init w ~f:(fun k -> (v lsr (w - 1 - k)) land 1)
let bits_to_string bits = String.of_list (List.map bits ~f:(fun b -> if b = 1 then '1' else '0'))

(* CRC parameters in catalogue form (Rocksoft model, non-reflected poly);
   the lane wants them left-aligned (architecture.md section 4.5). *)
let crc_cfg t ~w ~poly ~init ~xorout ~residue ~refout =
  let la v = (v lsl (32 - w)) land 0xFFFF_FFFF in
  cfg t L.addr_crc_poly (la poly);
  cfg t L.addr_crc_init (la init);
  cfg t L.addr_crc_xorout (la xorout);
  cfg t L.addr_crc_residue (la residue);
  w, refout
;;

let ctrl t ?(crc_w = 0) ?(refout = 0) ?(stuff_n = 0) ?(kind = 0) ?(idle_bits = 0) () =
  cfg
    t
    L.addr_ctrl
    ((crc_w land 31)
     lor (refout lsl 5)
     lor (stuff_n lsl 8)
     lor (kind lsl 12)
     lor (idle_bits lsl 16))
;;

let ldiv t clocks = cfg t L.addr_ldiv (clocks * 256)

(* MODE helpers. *)
let m_tx = 1
let m_rx = 2
let m_crc_tx = 4
let m_crc_rx = 8
let m_stuff = 16
let m_codec c = c lsl 5
let m_diff = 128
let m_sync = 256
let m_loop = 512
let m_rx_inv = 1024
let m_tx_inv = 2048

(* Line samples, one per [period] clocks starting at clock [from]: the
   value after the clock in which the boundary fell. *)
let samples t ~from ~period ~count =
  let a = Queue.to_array t.trace in
  List.init count ~f:(fun k ->
    let idx = from + (k * period) in
    if idx < Array.length a then Some a.(idx) else None)
  |> List.filter_opt
;;

(* One character per sample: '.' not driven, '0'/'1' line_p, or for a
   differential lane 'J' (p=1,n=0), 'K' (p=0,n=1), '0' SE0. *)
let render ?(diff = false) l =
  String.of_list
    (List.map l ~f:(fun (p, n, oe) ->
       if oe = 0
       then '.'
       else if not diff
       then if p = 1 then '1' else '0'
       else (
         match p, n with
         | 1, 0 -> 'J'
         | 0, 1 -> 'K'
         | 0, 0 -> '0'
         | _ -> '?')))
;;

(* Queue [bits] and take [receive] received bits, taking whatever has
   arrived while waiting for queue room, as two engines would. *)
let send_receive ?(after_push = fun () -> ()) t bits ~receive =
  let got = Queue.create () in
  let drain () =
    let n = min (rx_count t) (receive - Queue.length got) in
    if n > 0
    then (
      let v = rx_data t in
      pulse t (fun c -> set c.rx_take 1 1; set c.rx_n 6 n);
      for k = 0 to n - 1 do
        Queue.enqueue got ((v lsr k) land 1)
      done)
    else cycle t
  in
  List.chunks_of bits ~length:8
  |> List.iter ~f:(fun chunk ->
    while tx_room t < List.length chunk do
      drain ()
    done;
    push_bits t chunk);
  after_push ();
  let deadline = t.clock + 100_000 in
  while Queue.length got < receive && t.clock < deadline do
    drain ()
  done;
  Queue.to_list got
;;
