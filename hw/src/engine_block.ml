(* Four engine contexts time-sliced on one pipeline (decision D-15,
   architecture.md section 2 and 3).

   Clock numbering: clock 0 is the first clock with [clear] low. Engine e owns
   the slot clocks 4k + e. One clock before its slot, the program memory is
   read at the engine's PC, so the instruction arrives on [pmem_dout] in the
   slot clock. The slot clock evaluates the divider, executes or stalls, and
   writes the context back at the end of the clock.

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
    }
  [@@deriving hardcaml]
end

(* Config register map, per engine (architecture.md section 3.3). *)
let cfg_regs spec (i : _ I.t) e : Signal.t Cfg.t =
  let we k = i.cfg_we &: (i.cfg_engine ==:. e) &: (i.cfg_addr ==:. k) in
  let field k hi lo ~reset =
    let spec = Reg_spec.override spec ~clear_to:(of_int ~width:(hi - lo + 1) reset) in
    reg spec ~enable:(we k) (select i.cfg_data hi lo)
  in
  { Cfg.entry = field 0 9 0 ~reset:0
  ; wrap_bottom = field 1 9 0 ~reset:0
  ; wrap_top = field 1 25 16 ~reset:0x3FF
  ; div = field 2 23 0 ~reset:0x100
  ; out_right = field 3 0 0 ~reset:1
  ; in_right = field 3 1 1 ~reset:1
  ; autopull = field 3 2 2 ~reset:0
  ; autopush = field 3 3 3 ~reset:0
  ; pull_bits = field 3 5 4 ~reset:0
  ; push_bits = field 3 7 6 ~reset:0
  ; side_base = field 3 10 8 ~reset:0
  ; side_count = field 3 13 12 ~reset:0
  ; out_base = field 3 18 16 ~reset:0
  ; in_base = field 3 22 20 ~reset:0
  }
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
  let spec = Reg_spec.create ~clock:i.clock ~clear:i.clear () in
  let slot = reg_fb spec ~width:2 ~f:(fun s -> s +:. 1) in
  let cycles = reg_fb spec ~width:32 ~f:(fun s -> s +:. 1) in
  let slot_is e = slot ==:. e in
  let engines = List.range 0 num_engines in
  let cfgs = List.map engines ~f:(cfg_regs spec i) in
  (* Host commands wait in a pending flag until the engine's next slot. *)
  let pending cmd e =
    reg_fb spec ~width:1 ~f:(fun p -> p &: ~:(slot_is e) |: bit cmd e)
  in
  let start_p = List.map engines ~f:(pending i.start) in
  let stop_p = List.map engines ~f:(pending i.stop) in
  let resume_p = List.map engines ~f:(pending i.resume) in
  let at_slot l = mux slot l in
  (* Contexts: one shared next-state bundle, each register enabled in its own
     slot. *)
  let next = Ctx.Of_signal.wires () in
  let ctxs =
    List.map engines ~f:(fun e -> Ctx.Of_signal.reg ~enable:(slot_is e) spec next)
  in
  let cur = Ctx.Of_signal.mux slot ctxs in
  let cfg = Cfg.Of_signal.mux slot cfgs in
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
      ~instr:pmem_dout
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
      reg spec ~enable:(slot_is e &: s.irq_set) s.irq_code)
  in
  (* Program memory port. The fetch for the next slot's engine uses the port
     unless that engine will not execute in its slot, in which case a pending
     host write or read takes the port instead. *)
  let next_slot = slot +:. 1 in
  let will_execute =
    mux
      next_slot
      (List.map engines ~f:(fun e ->
         (List.nth_exn ctxs e).state
         ==:. state_running
         &: ~:(List.nth_exn start_p e)
         &: ~:(List.nth_exn stop_p e)))
  in
  let pm_grant = (i.pm_we |: i.pm_re) &: ~:will_execute in
  let pm_write = pm_grant &: i.pm_we in
  let fetch_pc = mux next_slot (List.map ctxs ~f:(fun c -> c.pc)) in
  (* Debug read port *)
  let dbg_ctx = Ctx.Of_signal.mux i.dbg_engine ctxs in
  let dbg_status =
    status_word
      dbg_ctx
      ~overflow:(mux i.dbg_engine overflow)
      ~irq:(mux i.dbg_engine irq)
  in
  let dbg_data =
    mux
      i.dbg_reg
      [ uresize dbg_ctx.pc 32
      ; uresize dbg_ctx.x 32
      ; uresize dbg_ctx.y 32
      ; dbg_ctx.osr
      ; dbg_ctx.isr
      ; dbg_status
      ; uresize dbg_ctx.tmo 32
      ; uresize (mux i.dbg_engine irq_code @: zero 3 @: dbg_ctx.delay) 32
      ]
  in
  let o =
    { O.pins_out = List.map ctxs ~f:(fun c -> c.pins_out)
    ; pins_oe = List.map ctxs ~f:(fun c -> c.pins_oe)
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
    ; pmem_wen = pm_write
    ; pmem_ren = ~:pm_write
    ; pmem_addr = mux2 pm_grant i.pm_addr fetch_pc
    ; pmem_din = i.pm_data
    ; lane_cmd = s.lane_cmd
    ; dbg_data
    ; trace_tick = s.tick
    ; trace_issue = s.issue
    ; trace_retire = s.retire
    ; trace_engine = slot
    ; trace_pc = cur.pc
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
