(* Four engine contexts time-sliced on one pipeline (decision D-15,
   architecture.md section 2 and 3).

   Clock numbering: clock 0 is the first clock with [clear] low. Engine e owns
   the slot clocks 4k + e. Two clocks before its slot, the program memory is
   read at the engine's PC. The word is on [pmem_dout] one clock before the
   slot, where it is decoded and registered, so neither the memory's access
   time (4.6 ns typical) nor the decode is in the execute path. The slot clock evaluates the divider, executes or stalls, and
   writes the context back at the end of the clock.

   The four contexts and their config registers are a ring of registers that
   moves one stage per clock: stage p holds engine (slot + p) mod 4. The
   pipeline always reads stage 0 and writes stage 3, so no mux selects a
   context and no result bus reaches four of them. That wiring did not route
   (docs/ai-log.md, 2026-12-19). Pins, sticky bits and FIFOs stay in place,
   because other blocks see them in every clock.

   LD and ST (v1.4, isa.md 4.7) use the engine's own fetch clock: an engine
   that issues one in slot clock s reads or writes memory in s + 2 instead of
   fetching, and completes on its next tick with the instruction kept in its
   context. Each engine owns its fetch clocks, so no engine and no host access
   ever waits for another engine's data access.

   Host-side ports (config writes, commands, FIFO access, program writes,
   debug reads) are the interface the host SPI block drives from day 3. Their
   timing is documented in architecture.md section 3.

   The program memory sits outside this block ([pmem_*] ports), so the block
   can be synthesized alone and later wired to the IHP SRAM macro.
   [Engine_sys] adds the behavioral memory for simulation. *)

open! Core
open! Hardcaml
open! Signal
open Isa
open Engine

let num_engines = 4

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; cfg_we : 'a
    ; cfg_engine : 'a [@bits 2]
    ; cfg_addr : 'a [@bits 2]
    ; cfg_data : 'a [@bits 32]
    ; start : 'a [@bits 4]
    ; stop : 'a [@bits 4]
    ; resume : 'a [@bits 4]
    ; sticky_clear : 'a [@bits 4]
    ; fifo_clear : 'a [@bits 4]
    ; tx_push : 'a [@bits 4]
    ; tx_data : 'a [@bits 32]
    ; rx_pop : 'a [@bits 4]
    ; pm_we : 'a
    ; pm_re : 'a
    ; pm_addr : 'a [@bits 10]
    ; pm_data : 'a [@bits 32]
    ; host_flag_set : 'a [@bits 8]
    ; host_flag_clr : 'a [@bits 8]
    ; pins_in : 'a list [@length 4] [@bits 8]
    ; lane0 : 'a Lane_status.t [@rtlprefix "lane0_"]
    ; lane1 : 'a Lane_status.t [@rtlprefix "lane1_"]
    ; dbg_engine : 'a [@bits 2]
    ; dbg_reg : 'a [@bits 3]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { pins_out : 'a list [@length 4] [@bits 8]
    ; pins_oe : 'a list [@length 4] [@bits 8]
    ; state : 'a list [@length 4] [@bits 3]
    ; irq : 'a [@bits 4]
    ; irq_code : 'a list [@length 4] [@bits 8]
    ; rx_overflow : 'a [@bits 4]
    ; tx_full : 'a [@bits 4]
    ; rx_empty : 'a [@bits 4]
    ; tx_level : 'a list [@length 4] [@bits 2]
    ; rx_level : 'a list [@length 4] [@bits 2]
    ; rx_data : 'a list [@length 4] [@bits 32]
    ; flags : 'a [@bits 8]
    ; cycles : 'a [@bits 32]
    ; cfg_rdata : 'a [@bits 32]
    ; pm_ack : 'a
    ; pm_rdata : 'a [@bits 32]
    ; pmem_men : 'a
    ; pmem_wen : 'a
    ; pmem_ren : 'a
    ; pmem_addr : 'a [@bits 10]
    ; pmem_din : 'a [@bits 32]
    ; lane_cmd : 'a Lane_cmd.t [@rtlprefix "lc_"]
    ; dbg_data : 'a [@bits 32]
    ; trace_tick : 'a
    ; trace_issue : 'a
    ; trace_retire : 'a
    ; trace_engine : 'a [@bits 2]
    ; trace_pc : 'a [@bits 10]
    ; slot_cfg : 'a [@bits 32]
    ; slot_dbg : 'a [@bits 32]
    ; slot_rx : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

let stage n = n land (num_engines - 1)

(* Config registers (architecture.md section 3.1), as a ring: stage p holds
   engine slot + p. A host write lands in the clock it is given, wherever the
   engine's config is at that moment. *)
let cfg_ring spec (i : _ I.t) ~slot : Signal.t Cfg.t list =
  let ring = List.init num_engines ~f:(fun _ -> Cfg.Of_signal.wires ()) in
  List.iteri ring ~f:(fun p this ->
    (* Stage p takes what stage p + 1 holds now: engine slot + p + 1. *)
    let from = List.nth_exn ring (stage (p + 1)) in
    let here = i.cfg_we &: (i.cfg_engine ==: slot +:. stage (p + 1)) in
    let field (old : Signal.t) k hi lo ~reset =
      let spec = Reg_spec.override spec ~reset_to:(of_int ~width:(hi - lo + 1) reset) in
      reg spec (mux2 (here &: (i.cfg_addr ==:. k)) (select i.cfg_data hi lo) old)
    in
    Cfg.Of_signal.assign
      this
      { Cfg.entry = field from.entry 0 9 0 ~reset:0
      ; wrap_bottom = field from.wrap_bottom 1 9 0 ~reset:0
      ; wrap_top = field from.wrap_top 1 25 16 ~reset:0x3FF
      ; div = field from.div 2 23 0 ~reset:0x100
      ; out_right = field from.out_right 3 0 0 ~reset:1
      ; in_right = field from.in_right 3 1 1 ~reset:1
      ; autopull = field from.autopull 3 2 2 ~reset:0
      ; autopush = field from.autopush 3 3 3 ~reset:0
      ; pull_bits = field from.pull_bits 3 5 4 ~reset:0
      ; push_bits = field from.push_bits 3 7 6 ~reset:0
      ; side_base = field from.side_base 3 10 8 ~reset:0
      ; side_count = field from.side_count 3 13 12 ~reset:0
      ; out_base = field from.out_base 3 18 16 ~reset:0
      ; in_base = field from.in_base 3 22 20 ~reset:0
      });
  ring
;;

(* Config register [k] as a 32-bit word, in the layout the host writes. *)
let cfg_word (c : Signal.t Cfg.t) k =
  let place fields =
    List.fold fields ~init:(zero 32) ~f:(fun acc (lo, v) ->
      acc |: sll (uresize v 32) lo)
  in
  match k with
  | 0 -> place [ 0, c.entry ]
  | 1 -> place [ 0, c.wrap_bottom; 16, c.wrap_top ]
  | 2 -> place [ 0, c.div ]
  | _ ->
    place
      [ 0, c.out_right
      ; 1, c.in_right
      ; 2, c.autopull
      ; 3, c.autopush
      ; 4, c.pull_bits
      ; 6, c.push_bits
      ; 8, c.side_base
      ; 12, c.side_count
      ; 16, c.out_base
      ; 20, c.in_base
      ]
;;

(* Debug read registers (architecture.md section 3.4). *)
let status_word (c : Signal.t Ctx.t) ~overflow ~irq =
  concat_msb
    [ zero 4
    ; irq
    ; overflow
    ; c.sp
    ; zero 2
    ; c.isr_bits
    ; zero 2
    ; c.osr_bits
    ; c.lsel
    ; c.t
    ; c.c
    ; c.z
    ; c.stalled
    ; c.state
    ]
;;

let create_full ~pmem_dout (i : _ I.t) =
  let spec = Reg_spec.create ~clock:i.clock ~reset:i.clear () in
  let slot = reg_fb spec ~width:2 ~f:(fun s -> s +:. 1) in
  let cycles = reg_fb spec ~width:32 ~f:(fun s -> s +:. 1) in
  let slot_is e = slot ==:. e in
  let engines = List.range 0 num_engines in
  (* Engine e's view of a ring: stage e - slot. *)
  let in_place ring e =
    List.init num_engines ~f:(fun s -> List.nth_exn ring (stage (e - s)))
  in
  let cfg_stages = cfg_ring spec i ~slot in
  let cfgs = List.map engines ~f:(fun e -> Cfg.Of_signal.mux slot (in_place cfg_stages e)) in
  (* Host commands wait in a pending flag until the engine's next slot. *)
  let pending cmd e =
    reg_fb spec ~width:1 ~f:(fun p -> p &: ~:(slot_is e) |: bit cmd e)
  in
  let start_p = List.map engines ~f:(pending i.start) in
  let stop_p = List.map engines ~f:(pending i.stop) in
  let resume_p = List.map engines ~f:(pending i.resume) in
  let at_slot l = mux slot l in
  (* Contexts: a ring. The slot's engine is in stage 0; its next state enters
     stage 3. Pin values and output enables stay in place, one register per
     engine, because the crossbar reads them in every clock. *)
  let next = Ctx.Of_signal.wires () in
  (* LD and ST (isa.md 4.7). An engine that issued one in slot clock s has its
     memory access in clock s + 2, from stage 2, in place of its fetch. In
     clock s + 3 the word an LD read is on [pmem_dout] while the engine moves
     from stage 1 to stage 0, and that move stores it in the context, where it
     stays until the completion tick, also across a stop. *)
  let mop_op (c : Signal.t Ctx.t) = select c.mop 19 15 in
  let take_load_word (c : Signal.t Ctx.t) =
    let load = c.macc &: (mop_op c ==:. op_ld) in
    { c with
      macc = gnd
    ; tcnt = mux2 load (select pmem_dout 31 16) c.tcnt
    ; wcnt = mux2 load (select pmem_dout 15 0) c.wcnt
    }
  in
  let q3 = Ctx.Of_signal.reg spec next in
  let q2 = Ctx.Of_signal.reg spec q3 in
  let q1 = Ctx.Of_signal.reg spec q2 in
  let q0 = Ctx.Of_signal.reg spec (take_load_word q1) in
  let ctx_stages = [ q0; q1; q2; q3 ] in
  let held v = List.map engines ~f:(fun e -> reg spec ~enable:(slot_is e) v) in
  let pins_out = held next.pins_out in
  let pins_oe = held next.pins_oe in
  let cur =
    { (List.hd_exn ctx_stages) with
      pins_out = at_slot pins_out
    ; pins_oe = at_slot pins_oe
    }
  in
  (* Every engine's context in place, for the test and lockstep ports. The
     chip does not use these views, so synthesis removes their muxes. *)
  let ctxs =
    List.map engines ~f:(fun e ->
      { (Ctx.Of_signal.mux slot (in_place ctx_stages e)) with
        pins_out = List.nth_exn pins_out e
      ; pins_oe = List.nth_exn pins_oe e
      })
  in
  let cfg = List.hd_exn cfg_stages in
  (* FIFOs *)
  let tx_pop = wire 1 in
  let rx_push = wire 1 in
  let rx_push_data = wire 32 in
  let txf =
    List.map engines ~f:(fun e ->
      Engine_fifo.create
        { Engine_fifo.I.clock = i.clock
        ; clear = i.clear
        ; flush = bit i.fifo_clear e
        ; push = bit i.tx_push e
        ; push_data = i.tx_data
        ; pop = slot_is e &: tx_pop
        })
  in
  let rxf =
    List.map engines ~f:(fun e ->
      Engine_fifo.create
        { Engine_fifo.I.clock = i.clock
        ; clear = i.clear
        ; flush = bit i.fifo_clear e
        ; push = slot_is e &: rx_push
        ; push_data = rx_push_data
        ; pop = bit i.rx_pop e
        })
  in
  let flags = wire 8 in
  let lane = Lane_status.Of_signal.mux cur.lsel [ i.lane0; i.lane1 ] in
  let s =
    step
      ~cfg
      ~cur
      ~cmd_start:(at_slot start_p)
      ~cmd_stop:(at_slot stop_p)
      ~cmd_resume:(at_slot resume_p)
      ~dec:
        (* An engine waiting for an LD or ST completion was not fetched: its
           instruction comes from its context. The memory address stands in
           for the offset, which the completion does not use. *)
        (Decoded.map
           (Decoded.of_word (mux2 q1.ldst (q1.mop @: zero 2 @: q1.maddr) pmem_dout))
           ~f:(reg spec))
      ~sample:(at_slot i.pins_in)
      ~tx_empty:(at_slot (List.map txf ~f:(fun f -> f.empty)))
      ~tx_head:(at_slot (List.map txf ~f:(fun f -> f.head)))
      ~rx_full:(at_slot (List.map rxf ~f:(fun f -> f.full)))
      ~flags
      ~cycles
      ~lane
  in
  Ctx.Of_signal.assign next s.next;
  tx_pop <== s.tx_pop;
  rx_push <== s.rx_push;
  rx_push_data <== s.rx_data;
  (* Shared event flags. One engine writes per clock. A host write can land in
     the same clock; a set from either side wins over a clear (R12, R19). *)
  flags
  <== reg_fb spec ~width:8 ~f:(fun f ->
    f &: ~:(s.flag_clr |: i.host_flag_clr) |: s.flag_set |: i.host_flag_set);
  (* Sticky host-visible bits, cleared by the host or by a start command. *)
  let starting e = slot_is e &: List.nth_exn start_p e in
  let sticky set e =
    reg_fb spec ~width:1 ~f:(fun v ->
      mux2
        (starting e)
        gnd
        (v &: ~:(bit i.sticky_clear e) |: (slot_is e &: set)))
  in
  let irq = List.map engines ~f:(sticky s.irq_set) in
  let overflow = List.map engines ~f:(sticky s.overflow_set) in
  let irq_code =
    List.map engines ~f:(fun e ->
      (* Start clears the code along with the sticky bit (R22, V-24). *)
      reg_fb spec ~width:8 ~f:(fun v ->
        mux2 (starting e) (zero 8) (mux2 (slot_is e &: s.irq_set) s.irq_code v)))
  in
  (* Program memory port. The fetch for the engine two slots ahead uses the
     port unless that engine will not execute in its slot, in which case a
     pending host write or read takes the port instead. The engine's context
     is settled: it was last written at the end of its slot two clocks ago. A
     command that arrives after the fetch only makes the fetched word unused. *)
  let fetch_slot = slot +:. 2 in
  let upcoming = q2 in
  let will_execute =
    upcoming.state
    ==:. state_running
    &: ~:(mux fetch_slot start_p)
    &: ~:(mux fetch_slot stop_p)
  in
  (* A data access always happens once its LD or ST has issued, even if a
     stop or start is now pending, so the host waits for it too. *)
  let mem_access = upcoming.macc in
  let mem_store = mem_access &: (mop_op upcoming ==:. op_st) in
  let pm_grant = (i.pm_we |: i.pm_re) &: ~:will_execute &: ~:mem_access in
  let pm_write = pm_grant &: i.pm_we in
  let fetch_pc = mux2 mem_access upcoming.maddr upcoming.pc in
  (* Debug registers of one engine *)
  let debug_word (c : Signal.t Ctx.t) ~engine =
    mux
      i.dbg_reg
      [ uresize c.pc 32
      ; uresize c.x 32
      ; uresize c.y 32
      ; c.osr
      ; c.isr
      ; status_word c ~overflow:(mux engine overflow) ~irq:(mux engine irq)
      ; uresize c.tmo 32
      ; uresize (mux engine irq_code @: zero 3 @: c.delay) 32
      ]
  in
  let dbg_data = debug_word (Ctx.Of_signal.mux i.dbg_engine ctxs) ~engine:i.dbg_engine in
  let o =
    { O.pins_out
    ; pins_oe
    ; state = List.map ctxs ~f:(fun c -> c.state)
    ; irq = concat_lsb irq
    ; irq_code
    ; rx_overflow = concat_lsb overflow
    ; tx_full = concat_lsb (List.map txf ~f:(fun f -> f.full))
    ; rx_empty = concat_lsb (List.map rxf ~f:(fun f -> f.empty))
    ; tx_level = List.map txf ~f:(fun f -> f.level)
    ; rx_level = List.map rxf ~f:(fun f -> f.level)
    ; rx_data = List.map rxf ~f:(fun f -> f.head)
    ; flags
    ; cycles
    ; cfg_rdata =
        mux
          i.cfg_engine
          (List.map cfgs ~f:(fun c -> mux i.cfg_addr (List.init 4 ~f:(cfg_word c))))
    ; pm_ack = pm_grant
    ; pm_rdata = pmem_dout
    ; pmem_men = vdd
    ; pmem_wen = pm_write |: mem_store
    ; pmem_ren = ~:(pm_write |: mem_store)
    ; pmem_addr = mux2 pm_grant i.pm_addr fetch_pc
    ; pmem_din = mux2 mem_access (upcoming.tcnt @: upcoming.wcnt) i.pm_data
    ; lane_cmd = s.lane_cmd
    ; dbg_data
    ; trace_tick = s.tick
    ; trace_issue = s.issue
    ; trace_retire = s.retire
    ; trace_engine = slot
    ; trace_pc = cur.pc
    ; slot_cfg = mux i.cfg_addr (List.init 4 ~f:(cfg_word cfg))
    ; slot_dbg = debug_word cur ~engine:slot
    ; slot_rx = at_slot (List.map rxf ~f:(fun f -> f.head))
    }
  in
  o, ctxs, cycles
;;

(* Synthesis view: the block with the SRAM data as an input port. *)
module Synth = struct
  module I = struct
    type 'a t =
      { core : 'a I.t [@rtlprefix ""]
      ; pmem_dout : 'a [@bits 32]
      }
    [@@deriving hardcaml]
  end

  module O = O

  let module_name = "chameleon_engine_block"

  let create (i : _ I.t) =
    let o, _, _ = create_full ~pmem_dout:i.pmem_dout i.core in
    o
  ;;
end
