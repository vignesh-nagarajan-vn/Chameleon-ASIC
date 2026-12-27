(* The same reading of a data sheet as plain software: one list of bits after the
   other, no registers. The circuits are tested against it. *)

open! Core

let bits_of ~width value (order : Sheet.Order.t) =
  let lsb_first = List.init width ~f:(fun i -> (value lsr i) land 1) in
  match order with
  | Lsb -> lsb_first
  | Msb -> List.rev lsb_first
;;

(* The CRC by long division: the message with [width] zeros behind it, the start value
   added to its first [width] bits, and the remainder of that. *)
let crc ~width ~poly ~init bits =
  let message = Array.of_list (bits @ List.init width ~f:(fun _ -> 0)) in
  for i = 0 to width - 1 do
    message.(i) <- message.(i) lxor ((init lsr (width - 1 - i)) land 1)
  done;
  let divisor = Array.init (width + 1) ~f:(fun i ->
    if i = 0 then 1 else (poly lsr (width - i)) land 1)
  in
  for i = 0 to List.length bits - 1 do
    if message.(i) = 1
    then
      for j = 0 to width do
        message.(i + j) <- message.(i + j) lxor divisor.(j)
      done
  done;
  Array.foldi message ~init:0 ~f:(fun i acc b ->
    if i >= List.length bits then (acc * 2) + b else acc)
;;

(* The keystream of the first answer: a register, highest bit out *)
let keystream (w : Sheet.Whiten.t) n =
  let rec go state n out =
    if n = 0
    then List.rev out
    else (
      let top = state lsr (w.width - 1) in
      let next = (state lsl 1) land ((1 lsl w.width) - 1) in
      go (if top = 1 then next lxor w.poly else next) (n - 1) (top :: out))
  in
  go w.seed n []
;;

(* [users] in the order of the fields. The chips of a frame, without idle line. *)
let chips (sheet : Sheet.t) ~users ~payload =
  let users = ref users in
  let sent = ref [] in
  (* (field number, value, its bits in wire order) of every unit, newest first *)
  let stream =
    match sheet.whiten with
    | None -> []
    | Some w ->
      let p, _, _ = Sheet.payload sheet in
      keystream w (p.bits * List.length payload)
  in
  let one i (f : Sheet.Field.t) value =
    sent := (i, value, bits_of ~width:f.bits value f.order) :: !sent
  in
  List.iteri sheet.fields ~f:(fun i f ->
    match f.kind with
    | Const { value } -> one i f value
    | User ->
      one i f (List.hd_exn !users);
      users := List.tl_exn !users
    | Length { add } -> one i f (List.length payload + add)
    | Payload _ -> List.iter payload ~f:(one i f)
    | Check { sum; init; xorout; start } ->
      let under = List.filter (List.rev !sent) ~f:(fun (j, _, _) -> j >= start) in
      let mask = (1 lsl f.bits) - 1 in
      let value =
        match sum with
        | Crc { poly } ->
          crc ~width:f.bits ~poly ~init (List.concat_map under ~f:(fun (_, _, b) -> b))
        | Sum -> List.fold under ~init ~f:(fun s (_, v, _) -> (s + v) land mask)
        | Xor -> List.fold under ~init ~f:(fun s (_, v, _) -> s lxor (v land mask))
      in
      one i f (value lxor xorout));
  let payload_index, payload_field =
    List.findi_exn sheet.fields ~f:(fun _ f ->
      match f.kind with
      | Payload _ -> true
      | _ -> false)
  in
  let units =
    List.rev !sent
    |> List.folding_map ~init:0 ~f:(fun n (i, _, bits) ->
      if i = payload_index && Option.is_some sheet.whiten
      then
        ( n + payload_field.bits
        , List.map2_exn bits (List.sub stream ~pos:n ~len:payload_field.bits) ~f:( lxor ) )
      else n, bits)
  in
  let digits s = String.to_list s |> List.map ~f:(fun c -> Char.to_int c - 48) in
  let bits =
    List.concat_map units ~f:(fun bits ->
      match sheet.wrap with
      | None -> bits
      | Some w ->
        let ones = List.sum (module Int) bits ~f:Fn.id in
        let parity =
          match w.parity with
          | None -> []
          | Some Even -> [ ones % 2 ]
          | Some Odd -> [ 1 - (ones % 2) ]
        in
        digits w.before @ bits @ parity @ digits w.after)
  in
  let bits =
    match sheet.stuff with
    | None -> bits
    | Some { n; kind } ->
      let rec go last same bits out =
        let due =
          same = n
          &&
          match kind with
          | Both -> true
          | Ones -> last = 1
          | Zeros -> last = 0
        in
        if due
        then go (1 - last) 1 bits ((1 - last) :: out)
        else (
          match bits with
          | [] -> List.rev out
          | b :: rest -> go b (if b = last then same + 1 else 1) rest (b :: out))
      in
      go (Sheet.head_bit sheet) 1 bits []
  in
  let rec encode state bits out =
    match bits with
    | [] -> String.concat (List.rev out)
    | _ ->
      let symbol, rest = List.split_n bits sheet.code.bits in
      let value = List.fold symbol ~init:0 ~f:(fun v b -> (v * 2) + b) in
      let chips, next = List.nth_exn (List.nth_exn sheet.code.table state) value in
      encode next rest (chips :: out)
  in
  sheet.head ^ encode (Sheet.first_state sheet) bits []
;;
