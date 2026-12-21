(* Test harness for Engine_sys: loads programs through the host port, writes
   config, starts engines, and records a per-clock trace.

   Clock numbering matches architecture.md section 3: clock 0 is the first
   clock after [clear] is released, and engine e owns slot clocks 4k + e.
   Every sample is taken with an explicit loop (Base's List.init does not
   promise to call its function in order). *)

open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Engine_sys.I) (Engine_sys.O)

type cfg =
  { entry : int
  ; wrap_bottom : int
  ; wrap_top : int
  ; div : int
  ; out_right : bool
  ; in_right : bool
  ; autopull : bool
  ; autopush : bool
  ; pull_bits : int
  ; push_bits : int
  ; side_base : int
  ; side_count : int
  ; out_base : int
  ; in_base : int
  }

let default_cfg =
  { entry = 0
  ; wrap_bottom = 0
  ; wrap_top = 0x3FF
  ; div = 0x100
  ; out_right = false (* the RTL resets to 1 (R9); tests set it explicitly *)
  ; in_right = false
  ; autopull = false
  ; autopush = false
  ; pull_bits = 32
  ; push_bits = 32
  ; side_base = 0
  ; side_count = 0
  ; out_base = 0
  ; in_base = 0
  }
;;

type event =
  { clock : int
  ; engine : int
  ; pc : int
  ; issue : bool
  ; retire : bool
  }

type lane_cmd =
  { lc_clock : int
  ; lc : int Engine.Lane_cmd.t
  }

type t =
  { sim : (Bits.t ref Engine_sys.I.t, Bits.t ref Engine_sys.O.t) Cyclesim.t
  ; si : Bits.t ref Engine_sys.I.t (* all inputs, lane config and lines included *)
  ; i : Bits.t ref Engine_block.I.t (* the engine block's inputs *)
  ; o : Bits.t ref Engine_sys.O.t (* after the clock edge: state for the next clock *)
  ; ob : Bits.t ref Engine_sys.O.t (* before the edge: values during the clock *)
  ; mutable clock : int
  ; mutable trace : event list (* newest first *)
  ; mutable pins : (int * int array) list (* clock, pins_out of each engine *)
  ; mutable lane_cmds : lane_cmd list
  ; mutable rx_words : (int * int * int) list (* clock, engine, word *)
  ; mutable hook : t -> unit (* runs before every clock, to drive inputs *)
  }

let set r v = r := Bits.of_int ~width:(Bits.width !r) v
let get r = Bits.to_int !r
let geti r = Bits.to_int !r

let cycle t =
  t.hook t;
  Cyclesim.cycle t.sim;
  let ob = t.ob.core in
  if geti ob.trace_tick = 1
  then
    t.trace
    <- { clock = t.clock
       ; engine = geti ob.trace_engine
       ; pc = geti ob.trace_pc
       ; issue = geti ob.trace_issue = 1
       ; retire = geti ob.trace_retire = 1
       }
       :: t.trace;
  (* The slot views the chip reads must equal the slot engine's RX head. *)
  let slot = geti ob.trace_engine in
  assert (geti ob.slot_rx = geti (List.nth_exn ob.rx_data slot));
  if geti t.i.dbg_engine = slot then assert (geti ob.slot_dbg = geti ob.dbg_data);
  if geti t.i.cfg_engine = slot then assert (geti ob.slot_cfg = geti ob.cfg_rdata);
  t.pins <- (t.clock, Array.of_list (List.map ob.pins_out ~f:geti)) :: t.pins;
  let lc = Engine.Lane_cmd.map ob.lane_cmd ~f:geti in
  if lc.tx_push + lc.rx_take + lc.mode_we + lc.crc_reset + lc.crc_emit + lc.line_we + lc.rx_arm
     > 0
  then t.lane_cmds <- { lc_clock = t.clock; lc } :: t.lane_cmds;
  t.clock <- t.clock + 1
;;

let cycles t n =
  for _ = 1 to n do
    cycle t
  done
;;

(* [~stub_lanes:false] runs the real lanes; by default the engines see the
   lane status inputs, which tests set by hand. *)
let create ?(stub_lanes = true) () =
  let sim =
    Sim.create ~config:Cyclesim.Config.trace_all (Engine_sys.create ~stub_lanes)
  in
  let t =
    { sim
    ; si = Cyclesim.inputs sim
    ; i = (Cyclesim.inputs sim).core
    ; o = Cyclesim.outputs sim
    ; ob = Cyclesim.outputs ~clock_edge:Before sim
    ; clock = 0
    ; trace = []
    ; pins = []
    ; lane_cmds = []
    ; rx_words = []
    ; hook = (fun _ -> ())
    }
  in
  t.i.clear := Bits.vdd;
  Cyclesim.reset sim;
  t.i.clear := Bits.gnd;
  (* Lanes idle by default: room for 32 bits, nothing received. *)
  set t.i.lane0.tx_room 32;
  set t.i.lane1.tx_room 32;
  set t.i.lane0.crc_emit_ready 1;
  set t.i.lane1.crc_emit_ready 1;
  t
;;

(* One host write into program memory; waits for the port. *)
let write_word t ~addr w =
  set t.i.pm_we 1;
  set t.i.pm_addr addr;
  set t.i.pm_data w;
  let rec go n =
    if n > 64 then failwith "program write never acknowledged";
    cycle t;
    if geti t.ob.core.pm_ack = 0 then go (n + 1)
  in
  go 0;
  set t.i.pm_we 0
;;

(* One host read of program memory; waits for the port. The word is on
   [pm_rdata] in the clock after the grant. *)
let read_word t ~addr =
  set t.i.pm_re 1;
  set t.i.pm_addr addr;
  let rec go n =
    if n > 64 then failwith "program read never acknowledged";
    cycle t;
    if geti t.ob.core.pm_ack = 0 then go (n + 1)
  in
  go 0;
  set t.i.pm_re 0;
  cycle t;
  Bits.to_int !(t.ob.core.pm_rdata)
;;

let load t ?(addr = 0) words =
  List.iteri words ~f:(fun k w -> write_word t ~addr:(addr + k) w)
;;

let code_of_bits = function
  | 32 -> 0
  | 8 -> 1
  | 16 -> 2
  | n -> failwithf "bad threshold %d" n ()
;;

let configure t ~engine (c : cfg) =
  let b v = if v then 1 else 0 in
  let words =
    [ c.entry
    ; c.wrap_bottom lor (c.wrap_top lsl 16)
    ; c.div
    ; b c.out_right
      lor (b c.in_right lsl 1)
      lor (b c.autopull lsl 2)
      lor (b c.autopush lsl 3)
      lor (code_of_bits c.pull_bits lsl 4)
      lor (code_of_bits c.push_bits lsl 6)
      lor (c.side_base lsl 8)
      lor (c.side_count lsl 12)
      lor (c.out_base lsl 16)
      lor (c.in_base lsl 20)
    ]
  in
  List.iteri words ~f:(fun k w ->
    set t.i.cfg_we 1;
    set t.i.cfg_engine engine;
    set t.i.cfg_addr k;
    set t.i.cfg_data w;
    cycle t);
  set t.i.cfg_we 0
;;

(* One host write to a lane config register (architecture.md section 3.1). *)
let lane_cfg t ~lane addr v =
  set t.si.lcfg_we 1;
  set t.si.lcfg_lane lane;
  set t.si.lcfg_addr addr;
  t.si.lcfg_data := Bits.of_int64 ~width:32 (Int64.of_int v);
  cycle t;
  set t.si.lcfg_we 0
;;

let pulse t (r : Bits.t ref) mask =
  set r mask;
  cycle t;
  set r 0
;;

let start t engines =
  pulse t t.i.start (List.fold engines ~init:0 ~f:(fun m e -> m lor (1 lsl e)))
;;

let tx_push t ~engine w =
  set t.i.tx_data w;
  pulse t t.i.tx_push (1 lsl engine)
;;

(* Pops one word from an engine's RX FIFO, or None when empty. *)
let rx_pop t ~engine =
  if (geti t.o.core.rx_empty lsr engine) land 1 = 1
  then None
  else (
    let w = geti (List.nth_exn t.o.core.rx_data engine) in
    pulse t t.i.rx_pop (1 lsl engine);
    Some w)
;;

let ctx t e : int Engine.Ctx.t =
  let c =
    match e with
    | 0 -> t.o.ctx0
    | 1 -> t.o.ctx1
    | 2 -> t.o.ctx2
    | _ -> t.o.ctx3
  in
  Engine.Ctx.map c ~f:geti
;;

let state t e = (ctx t e).state
let set_pins_in t ~engine v = set (List.nth_exn t.i.pins_in engine) v
let flags t = geti t.o.core.flags

let run_until t ~max ~f =
  let rec go n =
    if f t then ()
    else if n >= max
    then failwith "run_until: limit reached"
    else (
      cycle t;
      go (n + 1))
  in
  go 0
;;

let run_until_stopped t ~engine ~max =
  run_until t ~max ~f:(fun t -> state t engine <> Chameleon_hw.Isa.state_running)
;;

(* Loads [prog] at [entry], configures engine [engine] and starts it. *)
let setup ?(engine = 0) ?(cfg = default_cfg) ?(pre = fun _ -> ()) prog =
  let t = create () in
  load t ~addr:cfg.entry prog;
  configure t ~engine cfg;
  pre t;
  start t [ engine ];
  t
;;

(* Runs a single-engine program until it leaves RUNNING. *)
let run ?engine ?cfg ?pre ?(max = 2000) prog =
  let t = setup ?engine ?cfg ?pre prog in
  let engine = Option.value engine ~default:0 in
  run_until t ~max:8 ~f:(fun t -> state t engine = Chameleon_hw.Isa.state_running);
  run_until_stopped t ~engine ~max;
  t
;;

let events t ~engine =
  List.rev t.trace |> List.filter ~f:(fun (e : event) -> e.engine = engine)
;;

(* Issue clocks of engine [engine] as (clock, pc) pairs. *)
let issues t ~engine =
  events t ~engine
  |> List.filter ~f:(fun e -> e.issue)
  |> List.map ~f:(fun e -> e.clock, e.pc)
;;

let state_name s =
  match s with
  | 0 -> "STOPPED"
  | 1 -> "RUNNING"
  | 2 -> "HALTED"
  | 3 -> "ILLEGAL"
  | 4 -> "STACK"
  | _ -> "?"
;;

let print_regs t e =
  let c = ctx t e in
  printf
    "%s pc=%d x=%04x y=%04x osr=%08x/%d isr=%08x/%d z=%d c=%d t=%d sp=%d lsel=%d out=%02x oe=%02x\n"
    (state_name c.state)
    c.pc
    c.x
    c.y
    c.osr
    c.osr_bits
    c.isr
    c.isr_bits
    c.z
    c.c
    c.t
    c.sp
    c.lsel
    c.pins_out
    c.pins_oe
;;

(* Pin value of engine [engine] at each clock in [from, until). *)
let pin_history t ~engine ~from ~until =
  List.rev t.pins
  |> List.filter_map ~f:(fun (c, a) ->
    if c >= from && c < until then Some a.(engine) else None)
;;
