(* The pieces that both circuits need, over any combinational algebra, so that the
   proofs can use them too. *)

open! Core
open! Hardcaml

(* The k steps of a CRC register for k input bits, the first one in the highest bit.
   Shifted to the left, [poly] without its highest term. *)
let crc_step (type a) (module B : Comb.S with type t = a) ~poly (reg : a) (bits : a) =
  let open B in
  let w = width reg in
  let p = of_int ~width:w poly in
  List.fold (bits_msb bits) ~init:reg ~f:(fun r bit ->
    let top = msb r ^: bit in
    let shifted = if w = 1 then gnd else lsbs r @: gnd in
    shifted ^: (repeat top w &: p))
;;

(* One step of the whitening register: (bit that goes out, next state). *)
let lfsr_step
  (type a)
  (module B : Comb.S with type t = a)
  (form : Reading.Lfsr_form.t)
  ~poly
  (reg : a)
  =
  let open B in
  let w = width reg in
  let p = of_int ~width:w poly in
  let parity x = reduce ~f:( ^: ) (bits_lsb x) in
  match form with
  | Galois_left -> msb reg, (lsbs reg @: gnd) ^: (repeat (msb reg) w &: p)
  | Galois_right -> lsb reg, (gnd @: msbs reg) ^: (repeat (lsb reg) w &: p)
  | Fibonacci_left -> msb reg, lsbs reg @: parity (reg &: p)
  | Fibonacci_right -> lsb reg, parity (reg &: p) @: msbs reg
;;

(* k steps: the k bits that go out, the first one in the highest bit, and the state. *)
let lfsr_steps (type a) (module B : Comb.S with type t = a) form ~poly ~k (reg : a) =
  let rec go n reg out =
    if n = 0
    then B.concat_msb (List.rev out), reg
    else (
      let bit, next = lfsr_step (module B) form ~poly reg in
      go (n - 1) next (bit :: out))
  in
  go k reg []
;;

(* A value cut or widened to the width of a sum. *)
let to_sum (type a) (module B : Comb.S with type t = a) ~fold ~width:c (value : a) =
  let open B in
  let w = width value in
  if w <= c || not fold
  then uresize value c
  else
    List.map (split_lsb ~exact:false ~part_width:c value) ~f:(fun x -> uresize x c)
    |> reduce ~f:( ^: )
;;

(* The first bit on the wire is the highest bit of the result. *)
let wire_order (type a) (module B : Comb.S with type t = a) (order : Sheet.Order.t) (x : a)
  =
  match order with
  | Msb -> x
  | Lsb -> B.reverse x
;;

(* The line code as a tree: a node is a state and the chips seen since its symbol
   began. [step] gives, for a node and a chip, what comes next. *)
module Decoder = struct
  type next =
    | Node of int
    | Symbol of
        { value : int
        ; root : int (* the node where the next symbol begins *)
        }
    | Illegal

  type t =
    { nodes : int
    ; steps : (next * next) list (* for chip 0, for chip 1 *)
    ; roots : int list (* of every state *)
    }

  let create (code : Sheet.Code.t) =
    let inner =
      List.concat_mapi code.table ~f:(fun state row ->
        List.concat_map row ~f:(fun (chips, _) ->
          List.init (String.length chips) ~f:(fun n -> state, String.prefix chips n)))
      |> List.dedup_and_sort ~compare:[%compare: int * string]
    in
    let index node =
      List.findi inner ~f:(fun _ n -> [%equal: int * string] n node) |> Option.map ~f:fst
    in
    let root state = Option.value_exn (index (state, "")) in
    let next (state, prefix) chip =
      let prefix = prefix ^ chip in
      match
        List.findi (List.nth_exn code.table state) ~f:(fun _ (c, _) -> String.equal c prefix)
      with
      | Some (value, (_, after)) -> Symbol { value; root = root after }
      | None ->
        (match index (state, prefix) with
         | Some n -> Node n
         | None -> Illegal)
    in
    { nodes = List.length inner
    ; steps = List.map inner ~f:(fun n -> next n "0", next n "1")
    ; roots = List.mapi code.table ~f:(fun s _ -> root s)
    }
  ;;
end

(* A multiplexer that may have one input. *)
let choose select = function
  | [ x ] -> x
  | xs -> Signal.mux select xs
;;
