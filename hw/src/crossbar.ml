(* Pin crossbar (docs/architecture.md section 5 and 5.1, register layout in
   docs/host-interface.md section 3.4).

   Output path: every output-capable pin picks one source, optionally inverts
   it and, on the bidirectional pins, applies an output enable source and open
   drain. One output register follows, so an engine pin register that changes
   at the end of slot clock c (visible in c + 1) reaches the pad in c + 2.

   Input path: pad, 2 synchronizer flops, optional glitch filter, input
   select, 1 register, engine. A pad value present in clock c - 3 is seen by
   an engine sampling in clock c (filter off).

   Lane inputs take the same path, selected by XL (D-27); reset: no pin.

   Reset map: uo_out[5:0] is engine 0 pins 5 to 0, uio is engine 1 with its
   output enables, every engine input k is input pin k. Nothing drives a
   bidirectional pin after reset, because engine output enables reset to 0. *)

open! Core
open! Hardcaml
open! Signal

let num_out = 6
let num_bidir = 8
let num_in = 13

(* Source codes *)
let src_lane = 32
let src_pass = 40
let src_const1 = 63

(* Register offsets from 0x1100 *)
let off_xo = 0x00
let off_xb = 0x08
let off_xi = 0x10
let off_xl = 0x14
let off_xf_ui = 0x18
let off_xf_uio = 0x19

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; we : 'a
    ; addr : 'a [@bits 5]
    ; wdata : 'a [@bits 32]
    ; pads : 'a [@bits 13] (* ui_in[4:0] in 4:0, uio_in in 12:5 *)
    ; pins_out : 'a list [@length 4] [@bits 8]
    ; pins_oe : 'a list [@length 4] [@bits 8]
    ; lane_value : 'a [@bits 4] (* lane 0 p, n, lane 1 p, n from bit 0 *)
    ; lane_oe : 'a [@bits 4]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { uo : 'a [@bits 6]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    ; pins_in : 'a list [@length 4] [@bits 8]
    ; lane_rx : 'a [@bits 4] (* lane 0 p, n, lane 1 p, n from bit 0 *)
    ; rdata : 'a [@bits 32] (* register [addr], combinational *)
    }
  [@@deriving hardcaml]
end

(* Takes a new value once [d] has differed from the output for N clocks in a
   row; code 0 (and 5 to 7) bypasses, 1 to 4 select N = 1, 2, 4, 8. *)
let glitch_filter spec ~code d =
  let last_count = mux code (List.map [ 0; 0; 1; 3; 7; 0; 0; 0 ] ~f:(of_int ~width:3)) in
  let q = wire 1 in
  let count = wire 3 in
  let differs = d ^: q in
  let take = differs &: (count ==: last_count) in
  let bypass = code ==:. 0 |: (code >:. 4) in
  (* While bypassed, the filter state follows the input, so turning a filter
     on starts from the current level. *)
  q <== reg spec (mux2 (bypass |: take) d q);
  count <== reg spec (mux2 (differs &: ~:take &: ~:bypass) (count +:. 1) (zero 3));
  mux2 bypass d q
;;

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~reset:i.clear () in
  let we k = i.we &: (i.addr ==:. k) in
  let cfg_reg k ~hi ~lo ~reset =
    let spec = Reg_spec.override spec ~reset_to:(of_int ~width:(hi - lo + 1) reset) in
    reg spec ~enable:(we k) (select i.wdata hi lo)
  in
  (* Inputs *)
  let filter_ui = cfg_reg off_xf_ui ~hi:14 ~lo:0 ~reset:0 in
  let filter_uio = cfg_reg off_xf_uio ~hi:23 ~lo:0 ~reset:0 in
  let filter_codes = split_lsb ~part_width:3 (filter_uio @: filter_ui) in
  let conditioned =
    List.map2_exn filter_codes (bits_lsb (reg spec (reg spec i.pads))) ~f:(fun code d ->
      glitch_filter spec ~code d)
  in
  let in_sel =
    List.init 4 ~f:(fun e -> cfg_reg (off_xi + e) ~hi:31 ~lo:0 ~reset:0x7654_3210)
  in
  let pins_in =
    List.map in_sel ~f:(fun sel ->
      split_lsb ~part_width:4 sel
      |> List.map ~f:(fun s -> mux s (conditioned @ [ gnd ]))
      |> concat_lsb
      |> reg spec)
  in
  (* Lane inputs: the same path as engine inputs, selects in XL (D-27). *)
  let lane_sel = cfg_reg off_xl ~hi:15 ~lo:0 ~reset:0xFFFF in
  let lane_rx =
    split_lsb ~part_width:4 lane_sel
    |> List.map ~f:(fun s -> mux s (conditioned @ [ gnd ]))
    |> concat_lsb
    |> reg spec
  in
  (* Outputs *)
  let sources ~engine ~lane =
    let engine = List.concat_map engine ~f:bits_lsb in
    let pad_to n l = l @ List.init (n - List.length l) ~f:(fun _ -> gnd) in
    engine @ bits_lsb lane
    |> pad_to src_pass
    |> (fun l -> l @ conditioned)
    |> pad_to src_const1
    |> fun l -> l @ [ vdd ]
  in
  assert (List.length (List.concat_map i.pins_out ~f:bits_lsb) = src_lane);
  let values = sources ~engine:i.pins_out ~lane:i.lane_value in
  let enables = sources ~engine:i.pins_oe ~lane:i.lane_oe in
  let outs =
    List.init num_out ~f:(fun n ->
      let src = cfg_reg (off_xo + n) ~hi:5 ~lo:0 ~reset:n in
      let inv = cfg_reg (off_xo + n) ~hi:17 ~lo:17 ~reset:0 in
      mux src values ^: inv, concat_msb [ inv; zero 11; src ])
  in
  let bidirs =
    List.init num_bidir ~f:(fun n ->
      let k = off_xb + n in
      let src = cfg_reg k ~hi:5 ~lo:0 ~reset:(8 + n) in
      let oe_src = cfg_reg k ~hi:13 ~lo:8 ~reset:(8 + n) in
      let od = cfg_reg k ~hi:16 ~lo:16 ~reset:0 in
      let inv = cfg_reg k ~hi:17 ~lo:17 ~reset:0 in
      let value = mux src values ^: inv in
      let enable = mux oe_src enables in
      ( value &: ~:od
      , enable &: ~:(od &: value)
      , concat_msb [ inv; od; zero 2; oe_src; zero 2; src ] ))
  in
  let rdata =
    let word k =
      if k < num_out
      then snd (List.nth_exn outs k)
      else if k >= off_xb && k < off_xb + num_bidir
      then (fun (_, _, w) -> w) (List.nth_exn bidirs (k - off_xb))
      else if k >= off_xi && k < off_xi + 4
      then List.nth_exn in_sel (k - off_xi)
      else if k = off_xl
      then lane_sel
      else if k = off_xf_ui
      then filter_ui
      else if k = off_xf_uio
      then filter_uio
      else gnd
    in
    mux i.addr (List.init 32 ~f:(fun k -> uresize (word k) 32))
  in
  { O.uo = reg spec (concat_lsb (List.map outs ~f:fst))
  ; uio_out = reg spec (concat_lsb (List.map bidirs ~f:(fun (v, _, _) -> v)))
  ; uio_oe = reg spec (concat_lsb (List.map bidirs ~f:(fun (_, e, _) -> e)))
  ; pins_in
  ; lane_rx
  ; rdata
  }
;;
