(* Random circuits through js_backend.ml and through Cyclesim.

     fuzz.exe SEED COUNT > circuits.mjs && node circuits.mjs

   Every circuit mixes all operators at widths from 1 to 80 bits with registers
   (reset, clear, enable) and memories. All its signals are outputs. The file
   holds the compiled circuits, the inputs, and what Cyclesim answered. *)

open Hardcaml
open Signal

let hex b = String.concat "," (List.init (Js_backend.words (Bits.width b)) (fun k -> string_of_int (Js_backend.int32_of_bits b k)))
let clocks = 60

let of_bits b = of_constant (Bits.to_constant b)

let random_bits rng w =
  (* Corner values are common: zero, ones, one bit, small numbers. *)
  match Random.State.int rng 8 with
  | 0 -> Bits.zero w
  | 1 -> Bits.ones w
  | 2 -> Bits.sll (Bits.uresize Bits.vdd w) (Random.State.int rng w)
  | _ -> Bits.of_bit_list (List.init w (fun _ -> Random.State.int rng 2))
;;

let circuit rng =
  let int = Random.State.int rng in
  let width () = match int 6 with 0 -> 1 | 1 -> 32 | 2 -> 31 + int 4 | 3 -> 1 + int 80 | _ -> 1 + int 33 in
  let inputs = List.init 6 (fun k -> Printf.sprintf "i%d" k, width ()) in
  let clock = input "clock" 1 and rst = input "rst" 1 in
  let pool = ref (List.map (fun (n, w) -> input n w) inputs) in
  let pick () = List.nth !pool (int (List.length !pool)) in
  let fit w s = if width () land 1 = 0 then uresize s w else sresize s w in
  let sized w = if int 6 = 0 then of_bits (random_bits rng w) else fit w (pick ()) in
  let bit () = let s = pick () in let k = int (Signal.width s) in select s k k in
  let spec w =
    let value () = of_bits (random_bits rng w) in
    let spec = if int 2 = 0 then Reg_spec.create () ~clock else Reg_spec.create () ~clock ~clear:(bit ()) in
    Reg_spec.override spec ~reset:rst ~reset_to:(value ()) ~clear_to:(value ())
  in
  for _ = 1 to 60 do
    let w = width () in
    let s =
      match int 16 with
      | 0 -> sized w +: sized w
      | 1 -> sized w -: sized w
      | 2 -> sized w &: sized w
      | 3 -> sized w |: sized w
      | 4 -> sized w ^: sized w
      | 5 -> let a = sized w in if int 2 = 0 then a ==: sized w else a ==: (a ^: uresize (bit ()) w)
      | 6 -> let a = sized w in if int 3 = 0 then a <: a +: uresize (bit ()) w else a <: sized w
      | 7 -> ~:(sized w)
      | 8 -> let w = 1 + int 16 in sized w *: sized (1 + int 16)
      | 9 | 10 ->
        let a = pick () in
        let hi = int (Signal.width a) in
        select a hi (int (hi + 1))
      | 11 | 12 -> concat_msb (List.init (1 + int 4) (fun _ -> let p = pick () in if Signal.width p > 40 then select p 39 0 else p))
      | 13 ->
        let sw = 1 + int 4 in
        mux (sized sw) (List.init (2 + int ((1 lsl sw) - 1)) (fun _ -> sized w))
      | 14 -> reg (spec w) ~enable:(if int 2 = 0 then vdd else bit ()) (sized w)
      | _ ->
        let w = 1 + int 32 and aw = 1 + int 4 in
        (multiport_memory
           (1 lsl aw)
           ~write_ports:
             [| { Write_port.write_clock = clock; write_address = sized aw; write_enable = bit (); write_data = sized w } |]
           ~read_addresses:[| sized aw |]).(0)
    in
    if Signal.width s <= 200 then pool := s :: !pool
  done;
  let outputs = List.mapi (fun k s -> output (Printf.sprintf "o%d" k) s) !pool in
  Circuit.create_exn ~name:"fuzz" outputs, inputs
;;

let () =
  let seed = int_of_string Sys.argv.(1) and count = int_of_string Sys.argv.(2) in
  print_endline "const run=[];";
  for k = seed to seed + count - 1 do
    let rng = Random.State.make [| k |] in
    let circuit, inputs = circuit rng in
    let names = List.map (fun s -> List.hd (names s)) (Circuit.outputs circuit) in
    let used = List.map (fun s -> List.hd (Signal.names s)) (Circuit.inputs circuit) in
    let inputs = List.filter (fun (n, _) -> List.mem n used) inputs in
    let { Js_backend.body; set_input } =
      Js_backend.compile circuit ~pads:(fun out ->
        Printf.sprintf "o=[%s];" (String.concat "," (List.concat_map (fun n -> Array.to_list (out n)) names)))
    in
    let at = ref (-1) in
    let sets =
      List.concat_map
        (fun (n, w) -> List.init (Js_backend.words w) (fun j -> incr at; set_input n j (Printf.sprintf "i[%d]" !at)))
        inputs
    in
    Printf.printf "run.push([%d,()=>{let o;%sreturn {reset,step(i){%sclock();return o;}};},[" k body (String.concat "" sets);
    let sim = Cyclesim.create circuit in
    Cyclesim.reset sim;
    for _ = 1 to clocks do
      let values = List.map (fun (n, w) -> let b = random_bits rng w in Cyclesim.in_port sim n := b; b) inputs in
      Cyclesim.cycle sim;
      let outs = List.map (fun n -> !(Cyclesim.out_port ~clock_edge:After sim n)) names in
      let row l = String.concat "," (List.map hex l) in
      Printf.printf "[[%s],[%s]]," (row values) (row outs)
    done;
    print_endline "]]);"
  done;
  print_endline
    {|let checked=0;
for(const [seed,create,rows] of run){
  const sim=create();sim.reset();
  rows.forEach(([i,want],clock)=>{
    const got=sim.step(i);
    if(got.length!==want.length)throw Error(`circuit ${seed}: ${got.length} words`);
    got.forEach((v,k)=>{if((v|0)!==want[k])throw Error(`circuit ${seed}, clock ${clock}, output word ${k}: ${v|0}, Cyclesim ${want[k]}`);checked++;});
  });
}
console.log(`PASS js_backend is Cyclesim on ${run.length} random circuits, ${checked} values`);|}
;;
