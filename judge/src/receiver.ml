(* A receiver for one protocol. It knows the data sheet and nothing else.

   It samples the line with a clock of its own, about 16 times a chip. Two flops bring
   the line into that clock. Every edge sets the phase again, and a chip is read 8
   clocks after the edge that began it, or 16 clocks after the last chip. *)

open! Core
open! Hardcaml
open! Signal

let samples_per_chip = 16

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; line : 'a
    }
  [@@deriving sexp_of, hardcaml]
end

(* Bits of [errors] *)
let error_names = [ "symbol"; "stuffing"; "around"; "length"; "constant"; "check" ]

module O = struct
  type 'a t =
    { value : 'a [@bits 16] (* a host value or a unit of payload ... *)
    ; valid : 'a (* ... for one clock *)
    ; units : 'a [@bits 6] (* units of payload in this frame *)
    ; frame : 'a (* one clock: a frame ended *)
    ; ok : 'a (* with [frame]: nothing was wrong *)
    ; errors : 'a [@bits 6] (* with [frame] *)
    ; busy : 'a (* a mark was found *)
    ; chip_strobe : 'a (* a chip is read *)
    }
  [@@deriving sexp_of, hardcaml]
end

(* Timing out of the edges: (a chip is read now, its level). *)
let recover_chips spec line =
  let sample = pipeline spec ~n:2 line in
  let before = reg spec sample in
  let edge = sample ^: before in
  let phase =
    reg_fb spec ~enable:vdd ~width:(Int.ceil_log2 samples_per_chip) ~f:(fun phase ->
      mux2 edge (one (width phase)) (phase +:. 1))
  in
  phase ==:. samples_per_chip / 2 &: ~:edge, sample
;;

let create ?(reading = Reading.first) (sheet : Sheet.t) (i : _ I.t) : _ O.t =
  let l = Layout.create sheet in
  let k = l.k in
  let spec = Reg_spec.create ~clock:i.clock ~clear:i.clear () in
  let strobe, chip = recover_chips spec i.line in
  let start = wire 1
  and stop = wire 1 in
  let in_frame = reg_fb spec ~enable:vdd ~width:1 ~f:(fun q -> start |: (q &: ~:stop)) in
  (* Idle line, then the mark *)
  let idle = of_int ~width:1 sheet.idle in
  let quiet_chips = sheet.max_run + reading.idle_before_mark in
  let quiet =
    reg_fb
      spec
      ~enable:strobe
      ~width:(num_bits_to_represent quiet_chips)
      ~f:(fun q -> mux2 (chip ==: idle) (mux2 (q ==:. quiet_chips) q (q +:. 1)) (zero (width q)))
  in
  let hunting =
    reg_fb spec ~enable:vdd ~width:1 ~f:(fun q ->
      q |: (quiet ==:. quiet_chips) &: ~:start &: ~:in_frame)
  in
  let mark = Sheet.mark_chips sheet in
  let seen = wire sheet.mark in
  let seen_next = lsbs seen @: chip in
  seen
  <== reg
        spec
        ~enable:(~:hunting |: strobe)
        (mux2 hunting seen_next (repeat idle sheet.mark));
  start <== (hunting &: strobe &: (seen_next ==: of_string (Int.to_string sheet.mark ^ "'b" ^ mark)));
  (* Chips to symbols *)
  let tree = Parts.Decoder.create sheet.code in
  let node_width = num_bits_to_represent (tree.nodes - 1) in
  let node = wire node_width in
  let row next =
    let node, whole, value, bad =
      match (next : Parts.Decoder.next) with
      | Node n -> n, 0, 0, 0
      | Symbol { value; root } -> root, 1, value, 0
      | Illegal -> 0, 0, 0, 1
    in
    concat_msb
      [ of_int ~width:1 bad
      ; of_int ~width:1 whole
      ; of_int ~width:k value
      ; of_int ~width:node_width node
      ]
  in
  let choose f = Parts.choose node (List.map tree.steps ~f:(fun s -> row (f s))) in
  let step = mux2 chip (choose snd) (choose fst) in
  let chip_in_frame = in_frame &: strobe in
  let first_node = of_int ~width:node_width (List.nth_exn tree.roots (Sheet.first_state sheet)) in
  node
  <== reg spec ~enable:(start |: chip_in_frame) (mux2 start first_node (select step (node_width - 1) 0));
  let symbol = select step (node_width + k - 1) node_width in
  let symbol_valid = chip_in_frame &: bit step (node_width + k) in
  let symbol_error = chip_in_frame &: msb step in
  (* Without the stuffed bits *)
  let stuffing =
    Stuffing.create sheet spec ~start ~valid:symbol_valid ~bit:(lsb symbol)
  in
  let stuff_error = symbol_valid &: stuffing.due &: (lsb symbol ==: stuffing.last_bit) in
  let closing = wire 1 in
  let valid = symbol_valid &: ~:(stuffing.due) &: ~:closing in
  (* Where in the frame *)
  let field = wire l.field_width
  and slot = wire l.slot_width
  and left = wire l.units_width in
  let place = Layout.Slot.create l ~field ~slot in
  let is_field p = Layout.per_field_bit l field (fun _ f -> p f.kind) in
  let in_payload = field ==:. l.payload_index in
  let in_check =
    is_field (function
      | Check _ -> true
      | _ -> false)
  in
  let unit_end = valid &: place.last in
  let field_end = unit_end &: (~:in_payload |: (left ==:. 1)) in
  let last_field = field ==:. Array.length l.fields - 1 in
  field
  <== reg
        spec
        ~enable:(start |: field_end)
        (mux2 (start |: last_field) (zero l.field_width) (field +:. 1));
  slot
  <== reg
        spec
        ~enable:(start |: valid)
        (mux2 (start |: place.last) (zero l.slot_width) (slot +:. 1));
  (* The data of a unit, in the order of the wire *)
  let data_valid = valid &: place.is_data in
  let unit_data = data_valid &: place.last_data in
  let plain =
    match sheet.whiten with
    | None -> symbol
    | Some w ->
      let state = wire w.width in
      let out, next = Parts.lfsr_steps (module Signal) reading.lfsr ~poly:w.poly ~k state in
      state
      <== reg
            spec
            ~enable:(start |: (data_valid &: in_payload))
            (mux2 start (of_int ~width:w.width w.seed) next);
      symbol ^: mux2 in_payload out (zero k)
  in
  let most = Array.fold l.fields ~init:0 ~f:(fun m f -> Int.max m f.bits) in
  let gather bits =
    let kept = Int.max 1 (most - k) in
    let q = wire kept in
    let next = if most = k then bits else q @: bits in
    q <== reg spec ~enable:data_valid (uresize next kept);
    uresize next most
  in
  let wire_plain = gather plain in
  let value_of data (f : Sheet.Field.t) =
    uresize (Parts.wire_order (module Signal) f.order (select data (f.bits - 1) 0)) most
  in
  let value data = Parts.choose field (Array.to_list l.fields |> List.map ~f:(value_of data)) in
  let value_plain = value wire_plain in
  (* Bits around the units *)
  let fixed_error = valid &: place.is_fixed &: (lsb symbol <>: place.fixed_bit) in
  let parity_error =
    match l.parity with
    | None -> gnd
    | Some parity ->
      let bit = if reading.parity_whitened then lsb symbol else lsb plain in
      let use = if reading.parity_covers_wrap then ~:(place.is_parity) else place.is_data in
      let q =
        (* [start]: a frame that was given up can leave a unit half read *)
        reg_fb spec ~enable:(start |: valid) ~width:1 ~f:(fun q ->
          mux2 (start |: place.last) gnd (mux2 use (q ^: bit) q))
      in
      let odd = [%equal: Sheet.Parity.t] parity Odd in
      valid &: place.is_parity &: (lsb symbol ^: q ^: of_bool odd)
  in
  (* Constants *)
  let const_error =
    let bad =
      Array.to_list l.fields
      |> List.map ~f:(fun f ->
        match f.kind with
        | Const { value } -> select value_plain (f.bits - 1) 0 <>:. value
        | _ -> gnd)
      |> Parts.choose field
    in
    unit_data &: bad
  in
  (* Length *)
  let length_error, units =
    let most = l.max_units in
    match
      Array.find_map l.fields ~f:(fun f ->
        match f.kind with
        | Length { add } -> Some (f, add)
        | _ -> None)
    with
    | None -> gnd, of_int ~width:l.units_width most
    | Some (f, add) ->
      let here =
        unit_data
        &: is_field (function
          | Length _ -> true
          | _ -> false)
      in
      let v = uresize (select value_plain (f.bits - 1) 0) (Int.max f.bits l.units_width + 1) in
      let units = v -:. add in
      let units = uresize units l.units_width in
      let bad = v <=:. add |: (v >:. add + most) in
      (* used in the same clock if the payload is the next field *)
      here &: bad, mux2 here units (reg spec ~enable:here units)
  in
  left
  <== reg
        spec
        ~enable:(start |: unit_end)
        (mux2 (in_payload &: ~:start) (left -:. 1) units);
  let check_error =
    match
      Array.find_map l.fields ~f:(fun f ->
        match f.kind with
        | Check { sum; init; xorout; _ } -> Some (f.bits, sum, init, xorout)
        | _ -> None)
    with
    | None -> gnd
    | Some (c, sum, init, xorout) ->
      let covered = Layout.per_field_bit l field (fun i _ -> Sheet.covered sheet i) in
      let q = wire c in
      let bits, value =
        if reading.check_whitened then symbol, value (gather symbol) else plain, value_plain
      in
      let enable, next =
        match sum with
        | Crc { poly } -> data_valid, Parts.crc_step (module Signal) ~poly q bits
        | Sum | Xor ->
          let add x =
            let x = Parts.to_sum (module Signal) ~fold:reading.fold_long_units ~width:c x in
            match sum with
            | Sum -> q +: x
            | _ -> q ^: x
          in
          ( unit_data
          , Parts.choose
              field
              (Array.to_list l.fields
               |> List.mapi ~f:(fun i f ->
                 if Sheet.covered sheet i then add (select value (f.bits - 1) 0) else q)) )
      in
      q <== reg spec ~enable:(start |: (enable &: covered)) (mux2 start (of_int ~width:c init) next);
      unit_data &: in_check &: (select value_plain (c - 1) 0 <>: (q ^: of_int ~width:c xorout))
  in
  (* The end, or an error after which the place in the frame is lost *)
  let finish = field_end &: last_field in
  let wait_for_stuffed = if reading.stuff_at_end then stuffing.due_next else gnd in
  closing <== reg_fb spec ~enable:vdd ~width:1 ~f:(fun q ->
    ~:start &: (q |: (finish &: wait_for_stuffed)) &: ~:stop);
  let lost = symbol_error |: stuff_error |: length_error in
  stop <== (lost |: (finish &: ~:wait_for_stuffed) |: (closing &: symbol_valid));
  let now =
    concat_lsb
      [ symbol_error
      ; stuff_error
      ; fixed_error |: parity_error
      ; length_error
      ; const_error
      ; check_error
      ]
  in
  let errors = wire (width now) in
  errors <== reg spec (mux2 start (zero (width now)) (errors |: now));
  let all_errors = errors |: now in
  let out =
    unit_data
    &: is_field (function
      | User | Payload _ -> true
      | _ -> false)
  in
  { value = reg spec ~enable:out (uresize value_plain 16)
  ; valid = reg spec out
  ; units = uresize units 6
  ; frame = reg spec stop
  ; ok = reg spec (stop &: (all_errors ==:. 0))
  ; errors = reg spec ~enable:stop all_errors
  ; busy = in_frame
  ; chip_strobe = strobe
  }
;;
