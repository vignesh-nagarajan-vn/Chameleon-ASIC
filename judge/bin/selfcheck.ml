(* selfcheck.exe FRAMES < sheets           every circuit against the definition in software
   selfcheck.exe FRAMES faults < sheets    a receiver built from a sheet with one wrong
                                           detail has to refuse or misread a frame *)

open! Core
open Judge
module Bench = Judge_sim.Bench

let frames_of n f =
  List.init n ~f:(fun n ->
    let jitter = if n = 0 then 0. else 0.1
    and drift =
      match n % 3 with
      | 0 -> 0.
      | 1 -> 0.01
      | _ -> -0.01
    in
    f ~jitter ~drift)
;;

let rng_of (sheet : Sheet.t) = Random.State.make [| String.hash sheet.name |]

let circuits frames sheets =
  let good_tx = ref 0
  and good_rx = ref 0 in
  List.iter sheets ~f:(fun (sheet : Sheet.t) ->
    let rng = rng_of sheet in
    let results =
      frames_of frames (fun ~jitter ~drift ->
        try Bench.check_frame ~jitter ~drift rng sheet with
        | exn -> raise_s [%message "circuit" (sheet.name : string) (exn : exn)])
    in
    let tx = List.for_all results ~f:(fun (a, _, _) -> a)
    and rx = List.for_all results ~f:(fun (_, b, _) -> b) in
    if tx then incr good_tx;
    if rx then incr good_rx;
    if not (tx && rx)
    then
      print_s
        [%message
          sheet.name
            (tx : bool)
            (rx : bool)
            ~frames:(List.map results ~f:trd3 : Bench.Frame.t list list)]);
  let n = List.length sheets in
  printf "%d sheets: %d senders and %d receivers agree with the definition\n" n !good_tx !good_rx;
  !good_tx = n && !good_rx = n
;;

let faults frames sheets =
  let seen = Hashtbl.create (module String)
  and all = Hashtbl.create (module String) in
  List.iter sheets ~f:(fun (sheet : Sheet.t) ->
    let rng = rng_of sheet in
    let fault, wrong = Fault.random rng sheet in
    let kind = Sexp.to_string [%sexp (fault : Fault.t)] in
    let good =
      frames_of frames (fun ~jitter ~drift ->
        let _, good, _ = Bench.check_frame ~receive_with:wrong ~jitter ~drift rng sheet in
        good)
    in
    Hashtbl.incr all kind;
    if List.for_all good ~f:Fn.id
    then printf "%s: %s not noticed\n" sheet.name kind
    else Hashtbl.incr seen kind);
  let total t = List.sum (module Int) (Hashtbl.data t) ~f:Fn.id in
  List.iter Fault.all ~f:(fun f ->
    let kind = Sexp.to_string [%sexp (f : Fault.t)] in
    let count t = Option.value (Hashtbl.find t kind) ~default:0 in
    printf "  %-20s %3d of %3d\n" kind (count seen) (count all));
  printf "%d of %d wrong details noticed\n" (total seen) (total all);
  total seen = total all
;;

let () =
  let sheets =
    In_channel.input_lines In_channel.stdin
    |> List.map ~f:(fun line -> Sheet.t_of_sexp (Sexp.of_string line))
  in
  let good =
    match Array.to_list (Sys.get_argv ()) with
    | [ _; frames ] -> circuits (Int.of_string frames) sheets
    | [ _; frames; "faults" ] -> faults (Int.of_string frames) sheets
    | _ -> failwith "selfcheck.exe FRAMES [faults] < sheets"
  in
  if not good then exit 1
;;
