(* The data sheet of a protocol, as judge/sheets.py writes it from the random number.
   judge/README.md says how every item is read. *)

open! Core

module Order = struct
  type t =
    | Msb
    | Lsb
  [@@deriving sexp, equal]
end

module Sum = struct
  type t =
    | Crc of { poly : int }
    | Sum
    | Xor
  [@@deriving sexp, equal]
end

module Field = struct
  type kind =
    | Const of { value : int }
    | User
    | Length of { add : int }
    | Payload of
        { max : int
        ; fixed : bool
        }
    | Check of
        { sum : Sum.t
        ; init : int
        ; xorout : int
        ; start : int
        }
  [@@deriving sexp, equal]

  type t =
    { bits : int
    ; order : Order.t
    ; kind : kind
    }
  [@@deriving sexp, equal]
end

module Stuff = struct
  type kind =
    | Ones
    | Zeros
    | Both
  [@@deriving sexp, equal]

  type t =
    { n : int
    ; kind : kind
    }
  [@@deriving sexp, equal]
end

module Parity = struct
  type t =
    | Even
    | Odd
  [@@deriving sexp, equal]
end

module Wrap = struct
  type t =
    { before : string
    ; after : string
    ; parity : Parity.t option
    }
  [@@deriving sexp, equal]
end

module Whiten = struct
  type t =
    { width : int
    ; poly : int
    ; seed : int
    }
  [@@deriving sexp, equal]
end

module Code = struct
  type t =
    { name : string
    ; bits : int
    ; level : bool
    ; table : (string * int) list list
    }
  [@@deriving sexp, equal]
end

type t =
  { name : string
  ; chip_rate : int
  ; idle : int
  ; gap : int
  ; head : string
  ; mark : int
  ; max_run : int
  ; code : Code.t
  ; stuff : Stuff.t option
  ; wrap : Wrap.t option
  ; whiten : Whiten.t option
  ; fields : Field.t list
  }
[@@deriving sexp, equal]

let idle_char t = if t.idle = 1 then '1' else '0'

(* The chips a receiver compares: the end of the head, after idle line. *)
let mark_chips t =
  let line = String.make 16 (idle_char t) ^ t.head in
  String.suffix line t.mark
;;

let last_chip t = Char.to_int t.head.[String.length t.head - 1] - Char.to_int '0'
let first_state t = if t.code.level then last_chip t else 0

(* The last chip of the head as a bit: the first bit of the count for stuffing. *)
let head_bit t =
  let before = Char.to_int t.head.[String.length t.head - 2] - Char.to_int '0' in
  let row = List.nth_exn t.code.table (if t.code.level then before else 0) in
  let chip = String.make 1 t.head.[String.length t.head - 1] in
  List.findi row ~f:(fun _ (chips, _) -> String.equal chips chip)
  |> Option.value_map ~f:fst ~default:0
;;

let payload t =
  List.find_map_exn t.fields ~f:(fun f ->
    match f.kind with
    | Payload { max; fixed } -> Some (f, max, fixed)
    | _ -> None)
;;

(* Bits of one unit on the wire, with the bits around it. *)
let unit_bits t (f : Field.t) =
  match t.wrap with
  | None -> f.bits
  | Some w ->
    String.length w.before + f.bits + Bool.to_int (Option.is_some w.parity)
    + String.length w.after
;;

(* Is field [i] under the check? *)
let covered t i =
  match
    List.findi t.fields ~f:(fun _ f ->
      match f.kind with
      | Check _ -> true
      | _ -> false)
  with
  | Some (c, { kind = Check { start; _ }; _ }) -> i >= start && i < c
  | _ -> false
;;
