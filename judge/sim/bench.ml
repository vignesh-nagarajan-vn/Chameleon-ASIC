(* Runs the circuits of one sheet in the Hardcaml simulator. The line between them is
   real time: the receiver samples it with its own clock, and edges can be moved. *)

open! Core
open! Hardcaml
open Judge
module Rx = Cyclesim.With_interface (Receiver.I) (Receiver.O)
module Tx = Cyclesim.With_interface (Sender.I) (Sender.O)

module Frame = struct
  type t =
    { values : int list
    ; ok : bool
    ; errors : string list
    }
  [@@deriving sexp, equal]
end

(* Values that fit a sheet: (host values, payload) *)
let random_values rng (sheet : Sheet.t) =
  let value bits = Random.State.int_incl rng 0 ((1 lsl bits) - 1) in
  let users =
    List.filter_map sheet.fields ~f:(fun f ->
      match f.kind with
      | User -> Some (value f.bits)
      | _ -> None)
  in
  let p, most, fixed = Sheet.payload sheet in
  let n = if fixed then most else Random.State.int_incl rng 1 most in
  users, List.init n ~f:(fun _ -> value p.bits)
;;

let bit x = Bits.of_int ~width:1 x

(* The chips that a sender circuit makes for one frame, from the head to the first
   chip of the gap. *)
let send ?reading (sheet : Sheet.t) ~users ~payload =
  let sim = Tx.create (Sender.create ?reading sheet) in
  let i = Cyclesim.inputs sim
  and o = Cyclesim.outputs ~clock_edge:Before sim in
  let index_now = (Cyclesim.outputs ~clock_edge:After sim).index in
  let words = Array.of_list (users @ payload) in
  i.clear := bit 1;
  Cyclesim.cycle sim;
  i.clear := bit 0;
  let idle_before = ref 0 in
  while not (Bits.to_bool !(o.ready)) do
    Cyclesim.cycle sim;
    incr idle_before
  done;
  i.start := bit 1;
  i.units := Bits.of_int ~width:6 (List.length payload);
  Cyclesim.cycle sim;
  i.start := bit 0;
  let chips = Buffer.create 256 in
  let step () =
    let index = Bits.to_int !index_now in
    i.word := Bits.of_int ~width:16 (if index < Array.length words then words.(index) else 0);
    Cyclesim.cycle sim
  in
  step ();
  let ready = ref false in
  while not !ready do
    (* the last of these clocks shows the line one clock before the end of the gap *)
    step ();
    Buffer.add_char chips (if Bits.to_bool !(o.line) then '1' else '0');
    ready := Bits.to_bool !(o.ready)
  done;
  (* the gap after the frame *)
  Buffer.contents chips
;;

(* The frames that the receiver circuit reads from a line. [chips] begin and end with
   idle line. A chip border moves by up to [jitter] chips to either side, and the
   clock of the receiver is fast by [drift]. *)
let receive ?reading ?(jitter = 0.) ?(drift = 0.) ?(phase = 0.) rng (sheet : Sheet.t) chips =
  let sim = Rx.create (Receiver.create ?reading sheet) in
  let i = Cyclesim.inputs sim
  and o = Cyclesim.outputs ~clock_edge:Before sim in
  i.line := bit sheet.idle;
  i.clear := bit 1;
  Cyclesim.cycle sim;
  i.clear := bit 0;
  let n = String.length chips in
  let border =
    Array.init (n + 1) ~f:(fun c ->
      Float.of_int c
      +. if Float.(jitter = 0.) then 0. else Random.State.float_range rng (-.jitter) jitter)
  in
  let period = 1. /. (16. *. (1. +. drift)) in
  let frames = ref []
  and values = ref []
  and chip = ref 0 in
  let clocks = Int.of_float (Float.of_int n /. period) in
  for c = 0 to clocks - 1 do
    let time = (Float.of_int c +. phase) *. period in
    while !chip < n - 1 && Float.( <= ) border.(!chip + 1) time do
      incr chip
    done;
    i.line := bit (Char.to_int chips.[!chip] - 48);
    Cyclesim.cycle sim;
    if Bits.to_bool !(o.valid) then values := Bits.to_int !(o.value) :: !values;
    if Bits.to_bool !(o.frame)
    then (
      let errors = Bits.to_int !(o.errors) in
      frames
      := { Frame.values = List.rev !values
         ; ok = Bits.to_bool !(o.ok)
         ; errors =
             List.filteri Receiver.error_names ~f:(fun b _ -> (errors lsr b) land 1 = 1)
         }
         :: !frames;
      values := [])
  done;
  List.rev !frames
;;

let idle sheet n = String.make n (Sheet.idle_char sheet)

(* One frame in both directions against the definition. Returns what went wrong. *)
let check_frame ?reading ?receive_with ?(jitter = 0.) ?(drift = 0.) rng (sheet : Sheet.t) =
  let users, payload = random_values rng sheet in
  let chips = Definition.chips sheet ~users ~payload in
  let sent = send ?reading sheet ~users ~payload in
  let gap = idle sheet sheet.gap in
  let good_sender =
    match String.chop_prefix sent ~prefix:chips with
    | None -> false
    | Some rest ->
      String.length rest = sheet.gap - 1
      && String.for_all rest ~f:(Char.equal (Sheet.idle_char sheet))
  in
  let frames =
    receive
      ?reading
      ~jitter
      ~drift
      ~phase:(Random.State.float rng 1.)
      rng
      (Option.value receive_with ~default:sheet)
      (idle sheet 30 ^ chips ^ gap)
  in
  let good_receiver =
    [%equal: Frame.t list] frames [ { values = users @ payload; ok = true; errors = [] } ]
  in
  good_sender, good_receiver, frames
;;
