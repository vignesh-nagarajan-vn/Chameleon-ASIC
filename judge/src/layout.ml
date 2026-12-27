(* Where the bits of a unit stand. A slot is one symbol of the line code: with bits
   around the units a symbol is one bit. *)

open! Core
open! Hardcaml
open! Signal

type t =
  { sheet : Sheet.t
  ; k : int (* bits of a symbol *)
  ; fields : Sheet.Field.t array
  ; before : string
  ; after : string
  ; parity : Sheet.Parity.t option
  ; slot_width : int
  ; field_width : int
  ; payload_index : int
  ; max_units : int
  ; fixed : bool
  ; units_width : int
  }

let data_slots t (f : Sheet.Field.t) = f.bits / t.k

let slots t f =
  String.length t.before + data_slots t f + Bool.to_int (Option.is_some t.parity)
  + String.length t.after
;;

let create (sheet : Sheet.t) =
  let k = sheet.code.bits in
  let before, after, parity =
    match sheet.wrap with
    | None -> "", "", None
    | Some w -> w.before, w.after, w.parity
  in
  let fields = Array.of_list sheet.fields in
  Array.iter fields ~f:(fun f ->
    if f.bits % k <> 0 then raise_s [%message "not whole symbols" (sheet.name : string)]);
  if k > 1 && Option.is_some sheet.wrap
  then raise_s [%message "bits around units need a code of one bit" (sheet.name : string)];
  let payload_index, max_units, fixed =
    Array.find_mapi_exn fields ~f:(fun i f ->
      match f.kind with
      | Payload { max; fixed } -> Some (i, max, fixed)
      | _ -> None)
  in
  let t =
    { sheet
    ; k
    ; fields
    ; before
    ; after
    ; parity
    ; slot_width = 0
    ; field_width = num_bits_to_represent (Array.length fields - 1)
    ; payload_index
    ; max_units
    ; fixed
    ; units_width = num_bits_to_represent max_units
    }
  in
  let most = Array.fold fields ~init:1 ~f:(fun m f -> Int.max m (slots t f)) in
  { t with slot_width = num_bits_to_represent (most - 1) }
;;

(* One constant for each field, chosen by the register [field]. *)
let per_field t field ~width f =
  Parts.choose field (Array.to_list t.fields |> List.mapi ~f:(fun i x -> of_int ~width (f i x)))
;;

let per_field_bit t field f = per_field t field ~width:1 (fun i x -> Bool.to_int (f i x))

(* What the slot of the present unit is for. *)
module Slot = struct
  type nonrec t =
    { is_data : Signal.t
    ; last_data : Signal.t
    ; data_slot : Signal.t (* counts the data symbols from 0 *)
    ; is_parity : Signal.t
    ; is_fixed : Signal.t (* a bit of [before] or [after] *)
    ; fixed_bit : Signal.t
    ; last : Signal.t
    }

  let create t ~field ~slot =
    let w = t.slot_width in
    let b = String.length t.before in
    let bits s = String.to_list s |> List.map ~f:(fun c -> of_int ~width:1 (Char.to_int c - 48)) in
    let last_data_slot = per_field t field ~width:w (fun _ f -> b + data_slots t f - 1) in
    let last_slot = per_field t field ~width:w (fun _ f -> slots t f - 1) in
    let from_data = slot >=:. b in
    let is_data = (if b = 0 then vdd else from_data) &: (slot <=: last_data_slot) in
    let past = slot -: last_data_slot in
    (* 1 for the first slot after the data *)
    let is_parity =
      if Option.is_none t.parity then gnd else ~:is_data &: from_data &: (past ==:. 1)
    in
    let before_bit = if b = 0 then gnd else Parts.choose slot (bits t.before) in
    let a = String.length t.after in
    let after_bit =
      if a = 0
      then gnd
      else (
        (* counted from the end, so that the parity bit does not matter *)
        let to_end = uresize (last_slot -: slot) (num_bits_to_represent (Int.max 1 (a - 1))) in
        Parts.choose to_end (List.rev (bits t.after)))
    in
    { is_data
    ; last_data = is_data &: (slot ==: last_data_slot)
    ; data_slot = slot -:. b
    ; is_parity
    ; is_fixed = ~:is_data &: ~:is_parity
    ; fixed_bit = (if b = 0 then after_bit else mux2 from_data after_bit before_bit)
    ; last = slot ==: last_slot
    }
  ;;
end
