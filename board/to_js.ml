(* The chip for the virtual board: the circuit of hw/src through the backend of
   playground/, with what a board adds. The board drives rst_n, silicon has no
   power-up value, and a board waits for its microcontroller most of the time,
   so clocks in which only the dividers count are not computed in full. *)

open Hardcaml
open Chameleon_hw

let same a b = Signal.Uid.equal (Signal.uid a) (Signal.uid b)

let () =
  let module C = Circuit.With_interface (Chip.I) (Chip.O) in
  let circuit = C.create_exn ~name:"chip" (Chip.create ~memory:Behavioral) in
  let { Js_backend.body; set_input } =
    Js_backend.compile circuit ~pads:(fun out ->
      Printf.sprintf "o=%s|(%s<<8)|(%s<<16);" (out "uo_out").(0) (out "uio_out").(0) (out "uio_oe").(0))
  in
  (* The registers with their first word, in the order of the backend. *)
  let registers =
    let at = ref 0 in
    Signal_graph.filter (Circuit.signal_graph circuit) ~f:Signal.Type.is_reg
    |> List.map (fun r ->
      let k = !at in
      at := k + Js_backend.words (Signal.width r);
      r, k)
  in
  let next (r : Signal.t) =
    match r with
    | Reg { d; _ } -> Js_backend.driver d
    | _ -> assert false
  in
  let one what l =
    match l with
    | [ (_, k) ] -> k
    | l -> failwith (Printf.sprintf "%d registers look like %s" (List.length l) what)
  in
  (* CYCLES: the only 32-bit register that is itself plus one. *)
  let cycles =
    one "CYCLES"
      (List.filter
         (fun (r, _) ->
           match next r with
           | Op2 { op = Signal_add; arg_a; arg_b; _ } ->
             Signal.width r = 32 && same (Js_backend.driver arg_a) r
             && (match Js_backend.driver arg_b with
                 | Const { constant; _ } -> Bits.to_int constant = 1
                 | _ -> false)
           | _ -> false)
         registers)
  in
  (* The reset synchronizer: two flops without a reset, and the second one
     holds all others in reset while it is low. *)
  let plain =
    List.filter
      (fun ((r : Signal.t), _) ->
        match r with
        | Reg { register; _ } -> Signal.is_empty register.reg_reset
        | _ -> false)
      registers
  in
  let released = one "the reset" (List.filter (fun (r, _) -> List.exists (fun (q, _) -> same (next r) q) plain) plain) in
  (* The dividers: one for sending and one for receiving in each lane, and those of the
     four engines, which pass through a ring of four registers, one place a clock. The
     rest of the chip sees a divider only through a few comparisons of its integer part:
     with 0, and for a receiver with the middle and the two quarters of its bit. That is
     checked here: any other use has to be a sum on the way back into a divider. *)
  let is_reg = Signal.Type.is_reg in
  let index r = snd (List.find (fun (q, _) -> same q r) registers) in
  let users_of = Hashtbl.create 20000 in
  let args (s : Signal.t) =
    match s with
    | Reg { d; register; _ } -> List.map Js_backend.driver (Js_backend.register_inputs register d)
    | s -> List.map Js_backend.driver (Js_backend.needs s)
  in
  Signal_graph.iter (Circuit.signal_graph circuit) ~f:(fun s ->
    match s with
    | Wire _ -> ()
    | s -> List.iter (fun a -> if not (Signal.is_empty a) then Hashtbl.add users_of (Signal.uid a) s) (args s));
  let users r = Hashtbl.find_all users_of (Signal.uid r) in
  let integer_part (s : Signal.t) = match s with Select { high = 23; low = 8; _ } -> true | _ -> false in
  let is_zero (s : Signal.t) = match s with Const { constant; _ } -> Bits.to_int constant = 0 | _ -> false in
  (* How the integer part of a divider is used: compared with 0, with something else, or less than. *)
  let comparisons r =
    List.concat_map users (List.filter integer_part (users r))
    |> List.map (fun (u : Signal.t) ->
      match u with
      | Op2 { op = Signal_eq; arg_b; _ } -> if is_zero (Js_backend.driver arg_b) then "=0" else "=x"
      | Op2 { op = Signal_lt; _ } -> "<x"
      | _ -> "?")
    |> List.sort_uniq compare
  in
  let dividers =
    List.filter (fun (r, _) -> Signal.width r = 24 && List.mem "=0" (comparisons r)) registers |> List.map fst
  in
  let rec ring r = let d = next r in if is_reg d then r :: ring d else [ r ] in
  let engine, lanes = List.partition (fun r -> List.length (ring r) = 4) dividers in
  let receive, send = List.partition (fun r -> List.length (comparisons r) > 1) lanes in
  let engines =
    match engine, receive, send with
    | [ r ], [ _; _ ], [ _; _ ] -> ring r
    | _ -> failwith "the dividers are not the ones this file knows"
  in
  if List.exists (fun r -> comparisons r <> [ "=0" ]) (engine @ send)
     || List.exists (fun r -> comparisons r <> [ "<x"; "=0"; "=x" ]) receive
  then failwith "a divider is compared in another way";
  let all = engines @ lanes in
  let rec only_back depth s =
    List.for_all
      (fun (u : Signal.t) ->
        match u with
        | Reg _ -> List.exists (same u) all
        | Select _ when integer_part u -> true
        | Op2 { op = Signal_add | Signal_sub; _ } | Mux _ | Select _ | Cat _ -> depth < 12 && only_back (depth + 1) u
        | _ -> false)
      (users s)
  in
  if not (List.for_all (only_back 0) all) then failwith "a divider is used in another way";
  (* The period of a lane: the 24-bit register that is added to its divider if it is at least 512. *)
  let period r =
    let rec sum depth (s : Signal.t) =
      let s = Js_backend.driver s in
      if depth = 0 then None else
      match s with
      | Op2 { op = Signal_add; arg_a; arg_b; _ } when same (Js_backend.driver arg_a) r -> Some (Js_backend.driver arg_b)
      | Reg _ -> None
      | s -> List.find_map (sum (depth - 1)) (Js_backend.needs s)
    in
    match sum 12 (next r) with
    | Some (Mux { cases; _ }) ->
      (match List.filter is_reg (List.map Js_backend.driver cases) with
       | [ p ] -> index p
       | _ -> failwith "a lane's period")
    | _ -> failwith "a lane's period"
  in
  let periods = List.map period receive in
  let engines = List.map index engines and receive = List.map index receive and send = List.map index send in
  let widths =
    List.concat_map
      (fun (r, at) ->
        let w = Signal.width r in
        List.init (Js_backend.words w) (fun k ->
          Printf.sprintf "width[%d]=%d;" (at + k) Js_backend.(mask (bits_in w k))))
      registers
    |> String.concat ""
  in
  (* The statements that compute the outputs, out of the text of clock(). *)
  let outputs =
    let mark = "s.set(n);" in
    let rec find i = if String.sub body i (String.length mark) = mark then i + String.length mark else find (i + 1) in
    let from = find 0 in
    String.sub body from (String.index_from body from '}' - from)
  in
  Printf.printf
    {|// Generated from hw/src by board/to_js.ml. Do not edit.
// createChip() returns the chip as it is before the first clock.
// run(count, ui_in, uio_in, rst_n, changed) runs project clocks with these inputs and
// calls changed(k, outputs) when clock k (from 1) moved an output. If that returns true
// it stops there. It returns the number of clocks that it ran. Outputs are
// uo_out | uio_out << 8 | uio_oe << 16. scramble(f) fills the registers and the
// program memory from f().
export function createChip({skip=true}={}){
let o=0;
%s
const R=n.length,width=new Int32Array(R),CYCLES=%d,E0=%d,E1=%d,E2=%d,E3=%d,TA=%d,TB=%d,RA=%d,RB=%d,PER=[%d,%d];
const ref=[0,1,2,3].map(()=>new Int32Array(R)),known=[false,false,false,false],was=[0,0,0];
const seenAt=new Int32Array(8192),next=new Int32Array(8192*6),mid=[0,0],low=[0,0],top=[0,0];
let calm=false,turn=0,age=1;
const moves=new Set([CYCLES,E0,E1,E2,E3,TA,TB,RA,RB]),fixed=[...Array(R).keys()].filter(i=>!moves.has(i));
function forget(){if(!calm)return;calm=false;turn=0;known.fill(false);age++;}
function like(r){for(const i of fixed)if(s[i]!==r[i])return false;return true;}
%s
%s
reset();
// The other registers also stay in reset at the edge on which the reset ends. Hardcaml's own
// simulator lets them go on that edge, one clock earlier than a flip-flop does.
function step(){const held=!s[%d];clock();if(held||!s[%d]){reset();%s}return o;}
function run(count,ui,uio,rst,changed){
%s%s%s
const same=ui===was[0]&&uio===was[1]&&rst===was[2];
was[0]=ui;was[1]=uio;was[2]=rst;
let seen=o,k=0,look=8;
if(!same)forget();
// Calm: every register but CYCLES and the dividers is where it was four clocks ago (the
// four engines take turns). As long as that lasts, a clock depends on whose turn it is
// and on what the comparisons say of the dividers. ref has the four states, next what each
// such case did to the dividers. A case that was seen is not computed again. A new one is.
while(k<count){
  if(skip&&(calm||k>=look)){
    if(!calm){calm=true;
      for(let i=0;i<2;i++){const d=s[PER[i]]<512?512:s[PER[i]];mid[i]=d>>>9;low[i]=d>>>10;top[i]=(d>>>8)-(d>>>10)&65535;}}
    let done=0,at=0;
    let e0=s[E0],e1=s[E1],e2=s[E2],e3=s[E3],a=s[TA],b=s[TB],c=s[RA],d=s[RB],y=s[CYCLES],p=turn;
    for(;;){
      const u=c>>>8,v=d>>>8;
      at=(p<<11)|(e0<256?1024:0)|(a<256?512:0)|(b<256?256:0)
        |(u===0?128:0)|(u===mid[0]?64:0)|(u<low[0]?32:0)|(u<top[0]?16:0)
        |(v===0?8:0)|(v===mid[1]?4:0)|(v<low[1]?2:0)|(v<top[1]?1:0);
      if(k>=count||seenAt[at]!==age)break;
      const e=e0+next[at*6]&16777215;
      e0=e1;e1=e2;e2=e3;e3=e;
      a=a+next[at*6+1]&16777215;b=b+next[at*6+2]&16777215;
      c=c+next[at*6+3]&16777215;d=d+next[at*6+4]&16777215;y=y+next[at*6+5]|0;
      p=p+1&3;k++;done++;
    }
    if(done){
      if(p!==turn)s.set(ref[p]);
      s[E0]=e0;s[E1]=e1;s[E2]=e2;s[E3]=e3;s[TA]=a;s[TB]=b;s[RA]=c;s[RB]=d;s[CYCLES]=y;
      n.set(s.subarray(0,R));
      turn=p;api.skipped+=done;
      if(k>=count)break;
    }
    if(!known[turn]){ref[turn].set(s.subarray(0,R));known[turn]=true;}
    step();k++;
    const to=turn+1&3;
    if(o!==seen){seen=o;look=k+8;forget();if(changed(k,o))return k;continue;}
    if(known[to]&&!like(ref[to])){look=k+16;forget();continue;}
    // "Set to 0" is not "plus something", unless it was 0 before.
    if((s[E3]||!e0)&&(s[TA]||!a)&&(s[TB]||!b)&&(s[RA]||!c)&&(s[RB]||!d)&&(s[CYCLES]||!y)){
      seenAt[at]=age;at*=6;
      next[at]=s[E3]-e0;next[at+1]=s[TA]-a;next[at+2]=s[TB]-b;next[at+3]=s[RA]-c;next[at+4]=s[RB]-d;next[at+5]=s[CYCLES]-y;
    }
    turn=to;
  }else{step();k++;if(o!==seen){seen=o;look=k+8;if(changed(k,o))return k;}}
}
return k;}
function scramble(f){forget();for(let k=0;k<R;k++)s[k]=n[k]=f()&width[k];for(let k=0;k<m0.length;k++)m0[k]=f();}
const api={run,scramble,skipped:0,outputs:()=>o,registers:()=>s.subarray(0,R),periods:PER,poke(i,v){s[i]=n[i]=v;forget();}};
return api;}
|}
    body cycles
    (List.nth engines 0) (List.nth engines 1) (List.nth engines 2) (List.nth engines 3)
    (List.nth send 0) (List.nth send 1) (List.nth receive 0) (List.nth receive 1)
    (List.nth periods 0) (List.nth periods 1)
    widths
    (set_input "ena" 0 "1")
    released released outputs
    (set_input "ui_in" 0 "ui") (set_input "uio_in" 0 "uio") (set_input "rst_n" 0 "rst")
;;
