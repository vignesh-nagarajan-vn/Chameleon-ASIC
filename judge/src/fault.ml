(* One wrong detail in a data sheet. A judge built from the wrong sheet has to refuse
   what the right sheet makes. *)

open! Core

type t =
  | Polynomial
  | Start_value
  | Final_xor
  | Order_of_a_field
  | Order_of_the_check
  | Line_code
  | Stuffing_length
  | Around_a_unit
  | Whitening
  | Constant
  | Length_offset
  | Head
[@@deriving sexp, enumerate, equal, compare]

let set_nth xs n x = List.mapi xs ~f:(fun i y -> if i = n then x else y)

let map_check (sheet : Sheet.t) ~f =
  let changed = ref false in
  let fields =
    List.map sheet.fields ~f:(fun (field : Sheet.Field.t) ->
      match field.kind with
      | Check c ->
        (match f field c.sum c.init c.xorout with
         | None -> field
         | Some (order, sum, init, xorout) ->
           changed := true;
           { field with order; kind = Check { sum; init; xorout; start = c.start } })
      | _ -> field)
  in
  Option.some_if !changed { sheet with fields }
;;

(* None if the sheet has no such detail. *)
let apply rng (sheet : Sheet.t) t =
  let below n = Random.State.int rng n in
  let flip bits x = x lxor (1 lsl below bits) in
  let other (o : Sheet.Order.t) : Sheet.Order.t =
    match o with
    | Msb -> Lsb
    | Lsb -> Msb
  in
  match t with
  | Polynomial ->
    map_check sheet ~f:(fun f sum init xorout ->
      match sum with
      | Crc { poly } -> Some (f.order, Crc { poly = flip f.bits poly }, init, xorout)
      | _ -> None)
  | Start_value -> map_check sheet ~f:(fun f sum init xorout -> Some (f.order, sum, flip f.bits init, xorout))
  | Final_xor -> map_check sheet ~f:(fun f sum init xorout -> Some (f.order, sum, init, flip f.bits xorout))
  | Order_of_the_check ->
    map_check sheet ~f:(fun f sum init xorout -> Some (other f.order, sum, init, xorout))
  | Order_of_a_field ->
    let which =
      List.filter_mapi sheet.fields ~f:(fun i f ->
        match f.kind with
        | (User | Payload _) when f.bits > 1 -> Some i
        | _ -> None)
    in
    (match which with
     | [] -> None
     | _ ->
       let i = List.nth_exn which (below (List.length which)) in
       let f = List.nth_exn sheet.fields i in
       Some { sheet with fields = set_nth sheet.fields i { f with order = other f.order } })
  | Line_code ->
    (* two symbols of one state trade places. Some random machines have a state that
       nothing leads to: a change there is no fault *)
    let rec reach found = function
      | [] -> found
      | s :: rest ->
        let next =
          List.nth_exn sheet.code.table s
          |> List.map ~f:snd
          |> List.dedup_and_sort ~compare:Int.compare
          |> List.filter ~f:(fun n -> not (List.mem found n ~equal:Int.equal))
        in
        reach (next @ found) (next @ rest)
    in
    let first = Sheet.first_state sheet in
    let states = reach [ first ] [ first ] |> List.sort ~compare:Int.compare in
    let state = List.nth_exn states (below (List.length states)) in
    let row = List.nth_exn sheet.code.table state in
    let a = below (List.length row) in
    let b = (a + 1 + below (List.length row - 1)) % List.length row in
    let row = set_nth (set_nth row a (List.nth_exn row b)) b (List.nth_exn row a) in
    Some { sheet with code = { sheet.code with table = set_nth sheet.code.table state row } }
  | Stuffing_length ->
    Option.map sheet.stuff ~f:(fun s ->
      { sheet with stuff = Some { s with n = (if s.n > 3 && below 2 = 0 then s.n - 1 else s.n + 1) } })
  | Around_a_unit ->
    Option.bind sheet.wrap ~f:(fun w ->
      match w.parity with
      | Some Even -> Some { sheet with wrap = Some { w with parity = Some Odd } }
      | Some Odd -> Some { sheet with wrap = Some { w with parity = Some Even } }
      | None ->
        (match String.length w.after with
         | 0 -> None
         | _ -> Some { sheet with wrap = Some { w with after = w.after ^ String.suffix w.after 1 } }))
  | Whitening ->
    (* a short payload uses only the first bits of the register. A change that comes out
       after them is no fault *)
    Option.map sheet.whiten ~f:(fun w ->
      let used =
        List.sum (module Int) sheet.fields ~f:(fun f ->
          match f.kind with
          | Payload { max; _ } -> max * f.bits
          | _ -> 0)
      in
      let rec change () =
        let changed =
          if below 2 = 0
          then { w with seed = flip w.width w.seed }
          else { w with poly = flip w.width w.poly }
        in
        let stream w = Definition.keystream w used in
        if List.equal Int.equal (stream w) (stream changed) then change () else changed
      in
      { sheet with whiten = Some (change ()) })
  | Constant | Length_offset ->
    let which =
      List.filter_mapi sheet.fields ~f:(fun i f ->
        match f.kind, t with
        | Const { value }, Constant ->
          Some (i, { f with kind = Const { value = flip f.bits value } })
        | Length { add }, Length_offset -> Some (i, { f with kind = Length { add = add + 1 } })
        | _ -> None)
    in
    if List.is_empty which
    then None
    else (
      let i, f = List.nth_exn which (below (List.length which)) in
      Some { sheet with fields = set_nth sheet.fields i f })
  | Head when Int.min sheet.mark (String.length sheet.head) < 2 -> None
  | Head ->
    (* a chip inside the mark, but not the last one: that is also the state of some codes *)
    let n = String.length sheet.head in
    let back = 1 + below (Int.min sheet.mark n - 1) in
    let at = n - 1 - back in
    Some
      { sheet with
        head =
          String.mapi sheet.head ~f:(fun i c ->
            if i <> at then c else if Char.equal c '1' then '0' else '1')
      }
;;

(* A random fault among those that the sheet has. *)
let random rng sheet =
  let found = List.filter_map all ~f:(fun t -> Option.map (apply rng sheet t) ~f:(fun s -> t, s)) in
  List.nth_exn found (Random.State.int rng (List.length found))
;;
