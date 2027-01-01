(* A small Hardcaml backend: a circuit as straight-line JavaScript.

   It walks the same circuit that Verilog generation and Cyclesim start from.
   Every signal is one or more 32-bit integers, low word first. A clock is: settle all combinational logic,
   compute the next value of each register and memory, commit, then settle the
   logic behind the outputs once more. That is Cyclesim's order with outputs
   taken after the edge. fuzz.ml compares the two on random circuits, and
   test_chip.py on the chip.

   V8 does not optimize very large functions, so the statements are cut into
   functions of moderate size. A value used in another function lives in the
   array s, all others are local constants. *)

open Hardcaml
module T = Signal.Type

let words w = (w + 31) / 32
let bits_in w k = min 32 (w - (32 * k))
let mask w = if w >= 32 then -1 else (1 lsl w) - 1

(* An expression cut to w bits. 32 bits are signed, fewer are not negative. *)
let cut w e = if w >= 32 then Printf.sprintf "(%s|0)" e else Printf.sprintf "(%s&%d)" e (mask w)

let int32_of_bits b k =
  let w = Bits.width b in
  let lo = 32 * k in
  let v = Bits.to_int (Bits.select b (min (w - 1) (lo + 31)) lo) in
  if v land 0x8000_0000 <> 0 then v - 0x1_0000_0000 else v
;;

let rec driver (s : Signal.t) =
  match s with
  | Wire { driver = d; _ } when not (Signal.is_empty !d) -> driver !d
  | _ -> s
;;

let register_inputs (r : T.register) d =
  let some s = if Signal.is_empty s then [] else [ s ] in
  (d :: some r.reg_clear) @ (if Signal.is_empty r.reg_clear then [] else [ r.reg_clear_value ])
  @ some r.reg_enable
;;

(* What a signal needs in the same clock. Registers and memories end a path. *)
let needs (s : Signal.t) =
  match s with
  | Op2 { arg_a; arg_b; _ } -> [ arg_a; arg_b ]
  | Mux { select; cases; _ } -> select :: cases
  | Cat { args; _ } -> args
  | Not { arg; _ } | Select { arg; _ } -> [ arg ]
  | Mem_read_port { read_address; _ } -> [ read_address ]
  | _ -> []
;;

type state =
  { registers : (Signal.t * int) list (* first word in s *)
  ; register_words : int
  ; memories : (Signal.t * int) list
  ; inputs : (string * int) list
  }

let find l s = List.find (fun (r, _) -> Signal.Uid.equal (Signal.uid r) (Signal.uid s)) l |> snd

(* One pass of combinational logic: a list of statements in order. *)
module Pass = struct
  type stmt =
    | Let of int * string
    | Do of string

  type t =
    { state : state
    ; uses : (string, int) Hashtbl.t
    ; done_ : (string, string array) Hashtbl.t
    ; mutable stmts : stmt list
    ; mutable next : int
    }

  let key s = Signal.Uid.to_string (Signal.uid s)

  let create state roots =
    let uses = Hashtbl.create 10000 in
    let rec visit s =
      let s = driver s in
      let n = Option.value (Hashtbl.find_opt uses (key s)) ~default:0 in
      Hashtbl.replace uses (key s) (n + 1);
      if n = 0 then List.iter visit (needs s)
    in
    List.iter visit roots;
    { state; uses; done_ = Hashtbl.create 10000; stmts = []; next = 0 }
  ;;

  let name t e =
    let v = t.next in
    t.next <- v + 1;
    t.stmts <- Let (v, e) :: t.stmts;
    Printf.sprintf "$%d$" v
  ;;

  let emit t e = t.stmts <- Do e :: t.stmts
  let is_atom e = String.length e < 14 && (e.[0] = '(' && e.[1] = '-' || not (String.contains e '('))

  let rec value t s : string array =
    let s = driver s in
    match Hashtbl.find_opt t.done_ (key s) with
    | Some v -> v
    | None ->
      let v = compute t s in
      let once = Hashtbl.find t.uses (key s) = 1 in
      let keep = once && Array.length v = 1 && String.length v.(0) < 400 in
      let v = if keep then v else Array.map (fun e -> if is_atom e then e else name t e) v in
      Hashtbl.replace t.done_ (key s) v;
      v

  (* Values that are read several times below need a name. *)
  and named t s = Array.map (fun e -> if is_atom e then e else name t e) (value t s)

  and compute t (s : Signal.t) =
    let w = Signal.width s in
    let n = words w in
    let p = Printf.sprintf in
    match s with
    | Empty -> failwith "empty signal"
    | Wire _ ->
      let at = List.assoc (List.hd (Signal.names s)) t.state.inputs in
      Array.init n (fun k -> p "s[%d]" (at + k))
    | Const { constant; _ } -> Array.init n (fun k ->
        let v = int32_of_bits constant k in
        if v < 0 then p "(%d)" v else string_of_int v)
    | Reg _ ->
      let at = find t.state.registers s in
      Array.init n (fun k -> p "s[%d]" (at + k))
    | Not { arg; _ } ->
      let a = value t arg in
      Array.init n (fun k -> cut (bits_in w k) (p "~%s" a.(k)))
    | Select { arg; high = _; low; _ } ->
      let a = named t arg in
      let from = Signal.width arg in
      Array.init n (fun k ->
        let lo = low + (32 * k) in
        let i = lo / 32 and sh = lo mod 32 in
        let width = bits_in w k in
        let first = if sh = 0 then a.(i) else p "(%s>>>%d)" a.(i) sh in
        let e =
          if sh + width <= 32 then first else p "(%s|(%s<<%d))" first a.(i + 1) (32 - sh)
        in
        if width = bits_in from i - sh && sh + width <= 32 && (width < 32 || sh = 0)
        then e
        else cut width e)
    | Cat { args; _ } ->
      let parts = Array.make n [] in
      let at = ref 0 in
      List.iter
        (fun arg ->
          let aw = Signal.width arg in
          let a = if words aw > 1 || (!at mod 32) + aw > 32 then named t arg else value t arg in
          Array.iteri
            (fun k e ->
              let lo = !at + (32 * k) in
              let i = lo / 32 and sh = lo mod 32 in
              if e <> "0"
              then (
                parts.(i) <- (if sh = 0 then e else p "(%s<<%d)" e sh) :: parts.(i);
                if sh + bits_in aw k > 32
                then parts.(i + 1) <- p "(%s>>>%d)" e (32 - sh) :: parts.(i + 1)))
            a;
          at := !at + aw)
        (List.rev args);
      Array.map
        (function
          | [] -> "0"
          | [ e ] -> e
          | l -> p "(%s)" (String.concat "|" l))
        parts
    | Mux { select; cases; _ } ->
      let sel = named t select in
      if Array.length sel > 1 then failwith "wide select";
      let cases = Array.of_list (List.map (value t) cases) in
      let last = Array.length cases - 1 in
      let top = Signal.width select - 1 in
      Array.init n (fun k ->
        (* A tree over the select bits. A select past the end takes the last case. *)
        let rec tree base bit =
          if base >= last || bit < 0
          then cases.(min base last).(k)
          else (
            let zero = tree base (bit - 1) and one = tree (base + (1 lsl bit)) (bit - 1) in
            if zero = one then zero else p "(%s&%d?%s:%s)" sel.(0) (1 lsl bit) one zero)
        in
        tree 0 top)
    | Mem_read_port { memory; read_address; _ } ->
      let a = value t read_address in
      [| p "(m%d[%s]|0)" (find t.state.memories memory) a.(0) |]
    | Op2 { op; arg_a; arg_b; _ } ->
      let wide = words (Signal.width arg_a) > 1 in
      let get = if wide then named t else value t in
      let a = get arg_a in
      let b = get arg_b in
      let each f = Array.init n (fun k -> p "(%s%s%s)" a.(k) f b.(k)) in
      let carry sign over =
        let c = ref "0" in
        Array.init n (fun k ->
          let sum = name t (p "(%s>>>0)%s(%s>>>0)%s%s" a.(k) sign b.(k) sign !c) in
          c := p "(%s%s?1:0)" sum over;
          cut (bits_in w k) sum)
      in
      let u = if Signal.width arg_a >= 32 then fun e -> p "(%s>>>0)" e else fun e -> e in
      (match op with
       | Signal_and -> each "&"
       | Signal_or -> each "|"
       | Signal_xor -> each "^"
       | Signal_add -> if wide then carry "+" ">4294967295" else [| cut w (p "(%s+%s)" a.(0) b.(0)) |]
       | Signal_sub -> if wide then carry "-" "<0" else [| cut w (p "(%s-%s)" a.(0) b.(0)) |]
       | Signal_mulu when w <= 32 -> [| cut w (p "Math.imul(%s,%s)" a.(0) b.(0)) |]
       | Signal_eq ->
         let same = List.map2 (p "%s===%s") (Array.to_list a) (Array.to_list b) in
         [| p "(%s?1:0)" (String.concat "&&" same) |]
       | Signal_lt ->
         let less = ref "false" in
         Array.iteri
           (fun k x -> less := p "(%s<%s||(%s===%s&&%s))" (u x) (u b.(k)) x b.(k) !less)
           (if wide then a else [||]);
         [| (if wide then p "(%s?1:0)" !less else p "(%s<%s?1:0)" (u a.(0)) (u b.(0))) |]
       | Signal_mulu | Signal_muls -> failwith "wide or signed multiply")
    | Multiport_mem _ | Inst _ -> failwith "not a value"
  ;;

  (* The statements as functions: their text and names. *)
  let functions t prefix ~first_free ~limit =
    let stmts = Array.of_list (List.rev t.stmts) in
    let text = function Let (_, e) | Do e -> e in
    let chunk = Array.make (Array.length stmts) 0 in
    let size = ref 0 and c = ref 0 in
    Array.iteri
      (fun i s ->
        size := !size + String.length (text s);
        if !size > limit then (incr c; size := 0);
        chunk.(i) <- !c)
      stmts;
    let home = Array.make t.next 0 in
    Array.iteri (fun i s -> match s with Let (v, _) -> home.(v) <- chunk.(i) | Do _ -> ()) stmts;
    let slot = Array.make t.next (-1) in
    let free = ref first_free in
    (* The text between two dollars is the number of a value. *)
    let pieces e = String.split_on_char '$' e in
    let refs f e = List.iteri (fun i x -> if i land 1 = 1 then f (int_of_string x)) (pieces e) in
    Array.iteri
      (fun i s ->
        refs (fun v -> if home.(v) <> chunk.(i) && slot.(v) < 0 then (slot.(v) <- !free; incr free))
          (text s))
      stmts;
    let out = Buffer.create 1_000_000 in
    let at = ref (-1) in
    Array.iteri
      (fun i s ->
        if chunk.(i) <> !at
        then (
          at := chunk.(i);
          Buffer.add_string out (Printf.sprintf "%sfunction %s%d(){\n" (if i > 0 then "}\n" else "") prefix !at));
        let e =
          String.concat ""
            (List.mapi
               (fun k x ->
                 if k land 1 = 0
                 then x
                 else (
                   let v = int_of_string x in
                   if home.(v) = chunk.(i) then "v" ^ x else Printf.sprintf "s[%d]" slot.(v)))
               (pieces (text s)))
        in
        Buffer.add_string out
          (match s with
           | Do _ -> e ^ "\n"
           | Let (v, _) when slot.(v) >= 0 -> Printf.sprintf "const v%d=s[%d]=%s;\n" v slot.(v) e
           | Let (v, _) -> Printf.sprintf "const v%d=%s;\n" v e))
      stmts;
    Buffer.add_string out "}\n";
    let calls = String.concat "" (List.init (!at + 1) (fun k -> Printf.sprintf "%s%d();" prefix k)) in
    Buffer.contents out, calls, !free
  ;;
end

(* The body of a JavaScript function that declares
     clock()        one clock, with the inputs as they are
     reset()        registers to their reset values, as Cyclesim.reset
   and the text of set_input name value for each word of an input. [pads] writes
   the statements that use the outputs: they run after each clock edge and get
   the words of an output from its name. *)
type t =
  { body : string
  ; set_input : string -> int -> string -> string
  }

let compile circuit ~(pads : (string -> string array) -> string) =
  let all = Signal_graph.filter (Circuit.signal_graph circuit) ~f:(fun _ -> true) in
  let register_words = ref 0 in
  let registers =
    List.filter_map
      (fun s ->
        if Signal.Type.is_reg s
        then (
          let at = !register_words in
          register_words := at + words (Signal.width s);
          Some (s, at))
        else None)
      all
  in
  let memories = List.filter Signal.Type.is_mem all |> List.mapi (fun i m -> m, i) in
  let first_free = ref !register_words in
  let inputs =
    List.map
      (fun s ->
        let at = !first_free in
        first_free := at + words (Signal.width s);
        List.hd (Signal.names s), at)
      (Circuit.inputs circuit)
  in
  let first_free = !first_free in
  let state = { registers; register_words = !register_words; memories; inputs } in
  let p = Printf.sprintf in
  let ports =
    List.concat_map
      (fun (m, i) ->
        match (m : Signal.t) with
        | Multiport_mem { write_ports; _ } -> Array.to_list write_ports |> List.map (fun w -> i, w)
        | _ -> [])
      memories
  in
  let next_roots =
    List.concat_map
      (fun ((s : Signal.t), _) ->
        match s with Reg { register; d; _ } -> register_inputs register d | _ -> [])
      registers
    @ List.concat_map
        (fun (_, (w : Signal.t Write_port.t)) -> [ w.write_enable; w.write_address; w.write_data ])
        ports
  in
  let clock = Pass.create state next_roots in
  List.iter
    (fun ((s : Signal.t), at) ->
      match s with
      | Reg { register = r; d; _ } ->
        let set v = String.concat "" (Array.to_list (Array.mapi (fun k e -> p "n[%d]=%s;" (at + k) e) v)) in
        let one s = (Pass.value clock s).(0) in
        let load = set (Pass.value clock d) in
        let load = if Signal.is_empty r.reg_enable then load else p "if(%s){%s}" (one r.reg_enable) load in
        let line =
          if Signal.is_empty r.reg_clear
          then load
          else (
            let level = Level.to_int r.reg_clear_level in
            p "if(%s===%d){%s}else{%s}" (one r.reg_clear) level (set (Pass.value clock r.reg_clear_value)) load)
        in
        Pass.emit clock line
      | _ -> ())
    registers;
  (* Everything is read before the first memory is written. *)
  let writes =
    List.map
      (fun (i, (w : Signal.t Write_port.t)) ->
        let get s = (Pass.named clock s).(0) in
        let en = get w.write_enable in
        let addr = get w.write_address in
        p "if(%s)m%d[%s]=%s;" en i addr (get w.write_data))
      ports
  in
  List.iter (Pass.emit clock) writes;
  (* Characters in one function. With 16,000, the last compiler of WebKit worked on one of them for over a
     second, and the whole page stood still meanwhile, although the chip runs in a worker. *)
  let limit = 4_000 in
  let clock_text, clock_calls, free = Pass.functions clock "c" ~first_free ~limit in
  let outputs = List.map (fun s -> List.hd (Signal.names s), s) (Circuit.outputs circuit) in
  let after = Pass.create state (List.map snd outputs) in
  Pass.emit after (pads (fun n -> Pass.named after (List.assoc n outputs)));
  let pads_text, pads_calls, size = Pass.functions after "p" ~first_free:free ~limit in
  let resets =
    List.concat_map
      (fun ((s : Signal.t), at) ->
        match s with
        | Reg { register = r; _ } when not (Signal.is_empty r.reg_reset) ->
          (match driver r.reg_reset_value with
           | Const { constant; _ } ->
             List.init (words (Signal.width s)) (fun k -> p "[%d,%d]" (at + k) (int32_of_bits constant k))
           | _ -> failwith "reset value is not constant")
        | _ -> [])
      registers
  in
  (* An input that drives nothing is not in the circuit. *)
  let set_input n k v =
    match List.assoc_opt n inputs with
    | Some at -> p "s[%d]=%s;" (at + k) v
    | None -> ""
  in
  let body =
    String.concat "\n"
      ((p "const s=new Int32Array(%d),n=new Int32Array(%d);" size !register_words
        :: List.map
             (fun ((m : Signal.t), i) ->
               match m with
               | Multiport_mem { size; _ } when Signal.width m <= 32 -> p "const m%d=new Int32Array(%d);" i size
               | _ -> failwith "memory wider than 32 bits")
             memories)
       @ [ clock_text ^ pads_text
         ; p "function clock(){%ss.set(n);%s}" clock_calls pads_calls
         ; p "function reset(){for(const [k,v] of [%s])s[k]=n[k]=v;}" (String.concat "," resets)
         ; ""
         ])
  in
  { body; set_input }
;;
