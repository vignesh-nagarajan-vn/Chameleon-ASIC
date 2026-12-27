(* A sender for one protocol: the data sheet as a circuit. Its clock is the chip rate:
   one clock, one chip, straight from a flop. *)

open! Core
open! Hardcaml
open! Signal

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; start : 'a (* when [ready]: send a frame *)
    ; units : 'a [@bits 6] (* units of payload; not used if the sheet fixes them *)
    ; word : 'a [@bits 16] (* the host value or unit of payload number [index] *)
    ; flip : 'a (* for tests: send the last bit of this symbol of payload wrong *)
    }
  [@@deriving sexp_of, hardcaml]
end

module O = struct
  type 'a t =
    { line : 'a
    ; ready : 'a
    ; index : 'a [@bits 6]
    ; payload : 'a (* a symbol of payload is taken in this clock *)
    }
  [@@deriving sexp_of, hardcaml]
end

let create ?(reading = Reading.first) (sheet : Sheet.t) (i : _ I.t) : _ O.t =
  let l = Layout.create sheet in
  let k = l.k in
  let spec = Reg_spec.create ~clock:i.clock ~clear:i.clear () in
  let head_length = String.length sheet.head in
  let begin_ = wire 1
  and body_starts = wire 1
  and body_ends = wire 1 in
  (* The head *)
  let in_head = reg_fb spec ~enable:vdd ~width:1 ~f:(fun q -> begin_ |: (q &: ~:body_starts)) in
  let head_count =
    reg_fb spec ~enable:vdd ~width:(num_bits_to_represent (head_length - 1)) ~f:(fun q ->
      mux2 in_head (q +:. 1) (zero (width q)))
  in
  let head_chip =
    Parts.choose
      head_count
      (String.to_list sheet.head |> List.map ~f:(fun c -> of_bool (Char.equal c '1')))
  in
  body_starts <== (in_head &: (head_count ==:. head_length - 1));
  (* The fields. [take]: the next symbol is wanted in this clock *)
  let in_body =
    reg_fb spec ~enable:vdd ~width:1 ~f:(fun q -> body_starts |: (q &: ~:body_ends))
  in
  let take = wire 1 in
  let exhausted = wire 1 in
  let symbol = wire k in
  let taken = take &: ~:exhausted in
  let stuffing = Stuffing.create sheet spec ~start:begin_ ~valid:taken ~bit:(lsb symbol) in
  let valid = taken &: ~:(stuffing.due) in
  let field = wire l.field_width
  and slot = wire l.slot_width
  and left = wire l.units_width in
  let place = Layout.Slot.create l ~field ~slot in
  let in_payload = field ==:. l.payload_index in
  let units =
    if l.fixed
    then of_int ~width:l.units_width l.max_units
    else reg spec ~enable:begin_ (uresize i.units l.units_width)
  in
  let unit_end = valid &: place.last in
  let field_end = unit_end &: (~:in_payload |: (left ==:. 1)) in
  let last_field = field ==:. Array.length l.fields - 1 in
  field
  <== reg
        spec
        ~enable:(begin_ |: field_end)
        (mux2 (begin_ |: last_field) (zero l.field_width) (field +:. 1));
  slot
  <== reg
        spec
        ~enable:(begin_ |: valid)
        (mux2 (begin_ |: place.last) (zero l.slot_width) (slot +:. 1));
  left <== reg spec ~enable:(begin_ |: unit_end) (mux2 (in_payload &: ~:begin_) (left -:. 1) units);
  let host = Layout.per_field_bit l field (fun _ f ->
    match f.kind with
    | User | Payload _ -> true
    | _ -> false)
  in
  let index =
    reg_fb spec ~enable:(begin_ |: (unit_end &: host)) ~width:6 ~f:(fun q ->
      mux2 begin_ (zero 6) (q +:. 1))
  in
  (* The bits of every field in the order of the wire *)
  let most = Array.fold l.fields ~init:0 ~f:(fun m f -> Int.max m f.bits) in
  let data_valid = valid &: place.is_data in
  let unit_data = data_valid &: place.last_data in
  let check_value = wire most in
  let value (f : Sheet.Field.t) =
    match f.kind with
    | Const { value } -> of_int ~width:f.bits value
    | User | Payload _ -> select i.word (f.bits - 1) 0
    | Length { add } -> uresize (uresize units (f.bits + l.units_width) +:. add) f.bits
    | Check _ -> select check_value (f.bits - 1) 0
  in
  let data =
    let last_slot = num_bits_to_represent (most / k - 1) in
    Array.to_list l.fields
    |> List.map ~f:(fun f ->
      let v = Parts.wire_order (module Signal) f.order (value f) in
      let symbols = split_msb ~part_width:k v in
      let at = uresize place.data_slot last_slot in
      let at = select at (num_bits_to_represent (Int.max 1 (List.length symbols - 1)) - 1) 0 in
      Parts.choose at symbols)
    |> Parts.choose field
  in
  let on_wire =
    match sheet.whiten with
    | None -> data
    | Some w ->
      let state = wire w.width in
      let out, next = Parts.lfsr_steps (module Signal) reading.lfsr ~poly:w.poly ~k state in
      state
      <== reg
            spec
            ~enable:(begin_ |: (data_valid &: in_payload))
            (mux2 begin_ (of_int ~width:w.width w.seed) next);
      data ^: mux2 in_payload out (zero k)
  in
  (* After the check and the parity, which stay those of the right data *)
  let payload_now = data_valid &: in_payload in
  let damaged = on_wire ^: uresize (i.flip &: in_payload) k in
  let () =
    match
      Array.find_map l.fields ~f:(fun f ->
        match f.kind with
        | Check { sum; init; xorout; _ } -> Some (f.bits, sum, init, xorout)
        | _ -> None)
    with
    | None -> check_value <== zero most
    | Some (c, sum, init, xorout) ->
      let covered = Layout.per_field_bit l field (fun i _ -> Sheet.covered sheet i) in
      let q = wire c in
      let enable, next =
        match sum with
        | Crc { poly } ->
          let bits = if reading.check_whitened then on_wire else data in
          data_valid, Parts.crc_step (module Signal) ~poly q bits
        | Sum | Xor ->
          if reading.check_whitened && Option.is_some sheet.whiten
          then failwith "a sum over whitened units is not built";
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
               |> List.mapi ~f:(fun n f -> if Sheet.covered sheet n then add (value f) else q)) )
      in
      q <== reg spec ~enable:(begin_ |: (enable &: covered)) (mux2 begin_ (of_int ~width:c init) next);
      check_value <== uresize (q ^: of_int ~width:c xorout) most
  in
  let parity_bit =
    match l.parity with
    | None -> gnd
    | Some parity ->
      let bit = mux2 place.is_data (if reading.parity_whitened then lsb on_wire else lsb data) place.fixed_bit in
      let use = if reading.parity_covers_wrap then ~:(place.is_parity) else place.is_data in
      let q =
        reg_fb spec ~enable:valid ~width:1 ~f:(fun q ->
          mux2 place.last gnd (mux2 use (q ^: bit) q))
      in
      q ^: of_bool ([%equal: Sheet.Parity.t] parity Odd)
  in
  let bit_of_unit =
    if Option.is_none sheet.wrap
    then damaged
    else mux2 place.is_data damaged (mux2 place.is_parity parity_bit place.fixed_bit)
  in
  symbol <== mux2 stuffing.due (repeat ~:(stuffing.last_bit) k) bit_of_unit;
  let fields_done =
    reg_fb spec ~enable:vdd ~width:1 ~f:(fun q -> ~:begin_ &: (q |: (field_end &: last_field)))
  in
  exhausted
  <== (fields_done &: if reading.stuff_at_end then ~:(stuffing.due) else vdd);
  (* Symbols to chips *)
  let longest =
    List.concat sheet.code.table
    |> List.fold ~init:0 ~f:(fun m (chips, _) -> Int.max m (String.length chips))
  in
  let states = List.length sheet.code.table in
  let state_width = num_bits_to_represent (Int.max 1 (states - 1)) in
  let count_width = num_bits_to_represent longest in
  let state = wire state_width in
  let entry =
    List.map sheet.code.table ~f:(fun row ->
      Parts.choose
        symbol
        (List.map row ~f:(fun (chips, next) ->
           concat_msb
             [ of_int ~width:state_width next
             ; of_int ~width:count_width (String.length chips - 1)
             ; of_string
                 (Int.to_string longest
                  ^ "'b"
                  ^ chips
                  ^ String.make (longest - String.length chips) '0')
             ])))
    |> Parts.choose state
  in
  state
  <== reg
        spec
        ~enable:(begin_ |: taken)
        (mux2
           begin_
           (of_int ~width:state_width (Sheet.first_state sheet))
           (select entry (longest + count_width + state_width - 1) (longest + count_width)));
  let rest = wire count_width in
  take <== (in_body &: (rest ==:. 0));
  rest
  <== reg
        spec
        (mux2 taken (select entry (longest + count_width - 1) longest)
           (mux2 (rest ==:. 0) rest (rest -:. 1)));
  let chips = wire longest in
  let shifted x = if longest = 1 then gnd else lsbs x @: gnd in
  chips <== reg spec (mux2 taken (shifted (select entry (longest - 1) 0)) (shifted chips));
  let body_chip = mux2 taken (bit entry (longest - 1)) (msb chips) in
  body_ends <== (take &: exhausted);
  (* The gap. From [start] to the first chip it is two clocks more *)
  let rest_chips = sheet.gap - 2 in
  let resting =
    reg_fb spec ~enable:vdd ~width:(num_bits_to_represent rest_chips) ~f:(fun q ->
      mux2 (in_head |: in_body |: begin_) (zero (width q)) (mux2 (q ==:. rest_chips) q (q +:. 1)))
  in
  let ready = resting ==:. rest_chips in
  begin_ <== (i.start &: ready);
  let idle = of_int ~width:1 sheet.idle in
  let line =
    reg
      (Reg_spec.override spec ~clear_to:idle)
      (mux2 in_head head_chip (mux2 (in_body &: ~:body_ends) body_chip idle))
  in
  { line; ready; index; payload = payload_now }
;;
