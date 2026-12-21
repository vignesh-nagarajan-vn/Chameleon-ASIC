(* One engine slot of the time-sliced pipeline (decision D-15).

   [step] is purely combinational. Given the context of the engine that owns
   the current slot, its configuration, the fetched instruction and the shared
   state, it returns the context to write back and the side effects of the
   slot (FIFO pops and pushes, event flags, lane commands). [Engine_block]
   holds the four contexts and calls [step] once per clock.

   Behavior follows docs/isa.md v1.4 exactly; section references below point
   there. Clarifications made while building this are in isa.md section 8. *)

open! Core
open! Hardcaml
open! Signal
open Isa

(* Per-engine configuration, written by the host (architecture.md 3.3). *)
module Cfg = struct
  type 'a t =
    { entry : 'a [@bits 10]
    ; wrap_bottom : 'a [@bits 10]
    ; wrap_top : 'a [@bits 10]
    ; div : 'a [@bits 24]
    ; out_right : 'a
    ; in_right : 'a
    ; autopull : 'a
    ; autopush : 'a
    ; pull_bits : 'a [@bits 2] (* 0: 32, 1: 8, 2: 16, 3: 32 *)
    ; push_bits : 'a [@bits 2]
    ; side_base : 'a [@bits 3]
    ; side_count : 'a [@bits 2]
    ; out_base : 'a [@bits 3]
    ; in_base : 'a [@bits 3]
    }
  [@@deriving hardcaml]
end

(* Architectural and internal state of one engine context. All fields reset to
   0; a start command loads [pc] from ENTRY and sets [state] to RUNNING. *)
module Ctx = struct
  type 'a t =
    { state : 'a [@bits 3]
    ; pc : 'a [@bits 10]
    ; x : 'a [@bits 16]
    ; y : 'a [@bits 16]
    ; osr : 'a [@bits 32]
    ; osr_bits : 'a [@bits 6]
    ; isr : 'a [@bits 32]
    ; isr_bits : 'a [@bits 6]
    ; z : 'a
    ; c : 'a
    ; t : 'a
    ; stk0 : 'a [@bits 10]
    ; stk1 : 'a [@bits 10]
    ; sp : 'a [@bits 2]
    ; tmo : 'a [@bits 16]
    ; lsel : 'a
    ; pins_out : 'a [@bits 8]
    ; pins_oe : 'a [@bits 8]
    ; prev_in : 'a [@bits 8] (* input sample of the previous tick *)
    ; acc : 'a [@bits 24] (* fractional divider accumulator *)
    ; delay : 'a [@bits 5] (* delay ticks still to wait *)
    ; stalled : 'a (* the instruction at [pc] has issued and is stalled *)
    ; wcnt : 'a [@bits 16] (* WAIT ticks: ticks still to pass *)
    ; tcnt : 'a [@bits 16] (* WAIT timeout counter *)
      (* LD and ST (isa.md 4.7). Between the issue tick and the completion tick,
         {tcnt, wcnt} holds the ST value, then the word LD read. A WAIT and an
         LD or ST are never in flight together, so they share these flops. *)
    ; ldst : 'a (* an LD or ST has issued and waits for its completion tick *)
    ; macc : 'a (* its memory access is due in the engine's next fetch clock *)
    ; mop : 'a [@bits 20] (* bits 31:12 of that LD or ST *)
    ; maddr : 'a [@bits 10] (* its memory address *)
    }
  [@@deriving hardcaml]
end

(* What a lane reports to the engines (stub until the lanes land on day 3,
   architecture.md section 4.5). *)
module Lane_status = struct
  type 'a t =
    { status : 'a [@bits 8]
    ; tx_room : 'a [@bits 6] (* free bits in the TX queue, 0 to 32 *)
    ; rx_count : 'a [@bits 6] (* received bits ready, 0 to 32 *)
    ; rx_data : 'a [@bits 32] (* received bits, first received in bit 0 *)
    ; crc : 'a [@bits 32] (* RX CRC after output reflection and final XOR *)
    ; crc_emit_ready : 'a (* TX queue has room for the CRC *)
    }
  [@@deriving hardcaml]
end

(* Commands from the executing engine to lane [lane]. At most one engine
   executes per clock, so one bus serves both lanes. Every strobe is a single
   clock pulse in the slot clock of the instruction that completes. *)
module Lane_cmd = struct
  type 'a t =
    { lane : 'a
    ; tx_push : 'a
    ; tx_n : 'a [@bits 6]
    ; tx_data : 'a [@bits 32]
    ; rx_take : 'a
    ; rx_n : 'a [@bits 6]
    ; mode_we : 'a
    ; mode : 'a [@bits 15]
    ; crc_reset : 'a [@bits 3] (* 0 TX, 1 RX, 2 preset B (v1.4) *)
    ; crc_emit : 'a
    ; line_we : 'a
    ; line : 'a [@bits 2]
    ; rx_arm : 'a
    }
  [@@deriving hardcaml]
end

(* A fetched word with the decoding that depends on nothing else, done in the
   clock before the slot and registered. Without this, the fan-out of the
   instruction bits into decode took a third of the slow corner's clock. *)
module Decoded = struct
  type 'a t =
    { instr : 'a [@bits 32]
    ; op_onehot : 'a [@bits 32]
    ; n : 'a [@bits 6] (* bit count, 1 to 32 *)
    ; n_comp : 'a [@bits 6] (* 32 - n, from 0 to 31 *)
    ; mask_n : 'a [@bits 32] (* the low n bits *)
    ; illegal : 'a (* reserved encoding (isa.md section 3) *)
    }
  [@@deriving hardcaml]

  let of_word instr =
    let c6 v = of_int ~width:6 v in
    let op = select instr 31 27 in
    let is o = op ==:. o in
    let cond = select instr 17 13 in
    let n =
      let f = select instr 4 0 in
      mux2 (f ==:. 0) (c6 32) (uresize f 6)
    in
    let is_flow = is op_jmp |: is op_call |: is op_ret in
    let mov_dst = select instr 17 14 in
    let mov_src = select instr 13 10 in
    let mov_op = select instr 9 8 in
    let lane_sub = select instr 17 15 in
    let evt_action = select instr 17 16 in
    let wait_src = select instr 15 12 in
    let reserved_op = op ==:. 15 |: (op >=:. 24 &: (op <=:. 29)) |: (op ==:. 31) in
    let mem_reg = select instr 17 15 in
    let mem_base = select instr 14 13 in
    { instr
    ; op_onehot = binary_to_onehot op
    ; n
    ; n_comp = c6 32 -: n
    ; mask_n = ~:(log_shift sll (ones 32) n)
    ; illegal =
        reserved_op
        |: (is_flow &: (cond >=:. num_conds))
        |: (is op_mov &: (mov_dst >=:. 9 |: (mov_src >=:. 9) |: (mov_op ==:. 3)))
        |: (is op_lane &: (lane_sub >=:. 6))
        |: (is op_evt &: (evt_action ==:. 3))
        |: (is op_wait &: (wait_src >=:. 6))
        |: (is op_ld &: (mem_reg >=:. 6 |: (mem_base ==:. 3)))
        |: (is op_st &: (mem_reg ==:. 7 |: (mem_base ==:. 3)))
    }
  ;;
end

type step_out =
  { next : Signal.t Ctx.t
  ; tick : Signal.t (* a tick of a running engine (issue, stall or delay) *)
  ; issue : Signal.t (* first evaluation of the instruction at [pc] *)
  ; retire : Signal.t (* the instruction completed this tick *)
  ; tx_pop : Signal.t
  ; rx_push : Signal.t
  ; rx_data : Signal.t
  ; flag_set : Signal.t
  ; flag_clr : Signal.t
  ; irq_set : Signal.t
  ; irq_code : Signal.t
  ; overflow_set : Signal.t
  ; lane_cmd : Signal.t Lane_cmd.t
  }

(* PULL_BITS and PUSH_BITS codes to a bit count. *)
let threshold code =
  mux code (List.map [ 32; 8; 16; 32 ] ~f:(fun v -> of_int ~width:6 v))
;;

let bit_dyn v idx = mux idx (bits_lsb v)

let rotl_dyn v amt =
  mux amt (List.init (width v) ~f:(fun k -> if k = 0 then v else rotl v k))
;;

let rotr_dyn v amt =
  mux amt (List.init (width v) ~f:(fun k -> if k = 0 then v else rotr v k))
;;

let merge ~old ~mask v = old &: ~:mask |: (v &: mask)

let step
  ~(cfg : Signal.t Cfg.t)
  ~(cur : Signal.t Ctx.t)
  ~cmd_start
  ~cmd_stop
  ~cmd_resume
  ~(dec : Signal.t Decoded.t)
  ~sample
  ~tx_empty
  ~tx_head
  ~rx_full
  ~flags
  ~cycles
  ~(lane : Signal.t Lane_status.t)
  =
  let c6 v = of_int ~width:6 v in
  let instr = dec.instr in
  (* Fields (isa.md section 3) *)
  let op = select instr 31 27 in
  let delay = select instr 26 22 in
  let ss_en = bit instr 21 in
  let ss = select instr 20 18 in
  let cond = select instr 17 13 in
  let idx = select instr 12 10 in
  let addr = select instr 9 0 in
  let imm16 = select instr 15 0 in
  let n = dec.n in
  let n_comp = dec.n_comp in
  let is o = bit dec.op_onehot o in
  (* Fractional divider (isa.md section 2). DIV below 1.0 counts as 1.0. *)
  let running = cur.state ==:. state_running in
  let div = mux2 (cfg.div <:. 0x100) (of_int ~width:24 0x100) cfg.div in
  let tick_now = select cur.acc 23 8 ==:. 0 in
  let acc_next = mux2 tick_now (cur.acc +: div -:. 0x100) (cur.acc -:. 0x100) in
  let no_cmd = ~:(cmd_start |: cmd_stop |: cmd_resume) in
  let tick = running &: tick_now &: no_cmd in
  let in_delay = cur.delay <>:. 0 in
  let ex = tick &: ~:in_delay in
  (* Conditions (isa.md 4.1) *)
  let x0 = cur.x ==:. 0 in
  let y0 = cur.y ==:. 0 in
  let osre = cur.osr_bits ==:. 0 in
  let pin_i = bit_dyn sample idx in
  let flag_i = bit_dyn flags idx in
  let lane_i = bit_dyn lane.status idx in
  let cond_true =
    mux
      cond
      [ vdd
      ; x0
      ; ~:x0
      ; y0
      ; ~:y0
      ; cur.x <>: cur.y
      ; pin_i
      ; ~:pin_i
      ; osre
      ; ~:osre
      ; cur.z
      ; ~:(cur.z)
      ; cur.c
      ; ~:(cur.c)
      ; cur.t
      ; ~:(cur.t)
      ; flag_i
      ; ~:flag_i
      ; lane_i
      ; ~:lane_i
      ; tx_empty
      ; rx_full
      ; gnd
      ]
  in
  (* Fields used below; reserved encodings are found in [Decoded]. *)
  let mov_dst = select instr 17 14 in
  let mov_src = select instr 13 10 in
  let mov_op = select instr 9 8 in
  let lane_sub = select instr 17 15 in
  let evt_action = select instr 17 16 in
  let wait_src = select instr 15 12 in
  let illegal = dec.illegal in
  let stack_err =
    is op_call &: cond_true &: (cur.sp ==:. 2) |: (is op_ret &: cond_true &: (cur.sp ==:. 0))
  in
  (* WAIT (isa.md 4.3) *)
  let tmo_en = bit instr 17 in
  let pol = bit instr 16 in
  let widx = select instr 2 0 in
  let consume = bit instr 3 in
  let w_pin = bit_dyn sample widx in
  let w_prev = bit_dyn cur.prev_in widx in
  let remaining = mux2 cur.stalled cur.wcnt cur.x in
  let pattern = (sample &: select cur.x 15 8) ==: select cur.x 7 0 in
  let wait_cond =
    mux
      wait_src
      [ w_pin ==: pol
      ; w_pin ==: pol &: (w_prev ==: ~:pol)
      ; pattern ==: pol
      ; bit_dyn flags widx ==: pol
      ; bit_dyn lane.status widx ==: pol
      ; remaining ==:. 0
      ; gnd
      ]
  in
  let tc = mux2 cur.stalled cur.tcnt cur.tmo in
  let timeout = tmo_en &: ~:wait_cond &: (tc ==:. 0) in
  let wait_done = wait_cond |: timeout in
  (* OUT and autopull (isa.md 4.2) *)
  let out_dst = select instr 17 15 in
  let needs_pull = cfg.autopull &: osre in
  let pull_bits = threshold cfg.pull_bits in
  let pulled =
    mux2
      cfg.out_right
      tx_head
      (mux cfg.pull_bits [ tx_head; sll tx_head 24; sll tx_head 16; tx_head ])
  in
  let osr_src = mux2 needs_pull pulled cur.osr in
  let obits_src = mux2 needs_pull pull_bits cur.osr_bits in
  let mask_n = dec.mask_n in
  let out_b = mux2 cfg.out_right (osr_src &: mask_n) (log_shift srl osr_src n_comp) in
  let osr_out = mux2 cfg.out_right (log_shift srl osr_src n) (log_shift sll osr_src n) in
  let obits_out = mux2 (obits_src <: n) (c6 0) (obits_src -: n) in
  let out_stall =
    needs_pull &: tx_empty |: (out_dst ==:. out_lane &: (lane.tx_room <: n))
  in
  (* IN and autopush *)
  let in_src = select instr 17 15 in
  let pins_rot = uresize (rotr_dyn sample cfg.in_base) 32 in
  let in_val =
    mux
      in_src
      [ pins_rot
      ; uresize cur.x 32
      ; uresize cur.y 32
      ; zero 32
      ; lane.rx_data
      ; lane.crc
      ; cur.osr
      ; cycles
      ]
  in
  let s_n = in_val &: mask_n in
  let isr_in =
    mux2
      cfg.in_right
      (log_shift srl cur.isr n |: log_shift sll s_n n_comp)
      (log_shift sll cur.isr n |: s_n)
  in
  let ibits_sum = uresize cur.isr_bits 7 +: uresize n 7 in
  let ibits_in = mux2 (ibits_sum >:. 32) (c6 32) (sel_bottom ibits_sum 6) in
  let autopush_hit = cfg.autopush &: (ibits_in >=: threshold cfg.push_bits) in
  let in_stall = in_src ==:. in_lane &: (lane.rx_count <: n) |: (autopush_hit &: rx_full) in
  (* LD and ST (isa.md 4.7). The issue tick computes the address and the ST
     value and stalls; the engine block does the memory access in the
     engine's next fetch clock. The completion tick (the next tick, with
     [cur.ldst] set) writes the LD word and the index increment. *)
  let mem_reg = select instr 17 15 in
  let mem_base = select instr 14 13 in
  let mem_inc = bit instr 12 in
  let is_mem = is op_ld |: is op_st in
  let mem_index =
    mux mem_base [ zero 10; sel_bottom cur.x 10; sel_bottom cur.y 10; zero 10 ]
  in
  let st_val =
    mux
      mem_reg
      [ uresize cur.x 32
      ; uresize cur.y 32
      ; cur.y @: cur.x
      ; cur.osr
      ; cur.isr
      ; pins_rot
      ; cycles
      ; zero 32
      ]
  in
  let ld_word = cur.tcnt @: cur.wcnt in
  let inc_x = mem_inc &: (mem_base ==:. base_x) in
  let inc_y = mem_inc &: (mem_base ==:. base_y) in
  (* PULL, PUSH *)
  let block = bit instr 17 in
  let stall =
    is op_wait &: ~:wait_done
    |: (is op_out &: out_stall)
    |: (is op_in &: in_stall)
    |: (is op_pull &: block &: tx_empty)
    |: (is op_push &: block &: rx_full)
    |: (is op_lane &: (lane_sub ==:. lane_crc_emit) &: ~:(lane.crc_emit_ready))
    |: (is_mem &: ~:(cur.ldst))
  in
  (* MOV *)
  let status16 =
    concat_msb [ flags; zero 2; rx_full; tx_empty; osre; cur.t; cur.c; cur.z ]
  in
  let mov_v =
    mux
      mov_src
      [ uresize sample 32
      ; uresize cur.x 32
      ; uresize cur.y 32
      ; zero 32
      ; cur.isr
      ; cur.osr
      ; uresize status16 32
      ; cycles
      ; uresize lane.status 32
      ; zero 32
      ]
  in
  let mov_fit w =
    let f = sel_bottom mov_v w in
    mux mov_op [ f; ~:f; reverse f; f ]
  in
  (* ALU (isa.md 4.4) *)
  let alu_op = select op 2 0 in
  let alu_y = bit instr 17 in
  let a = mux2 alu_y cur.y cur.x in
  let b = mux2 (bit instr 16) (mux2 (bit instr 0) cur.y cur.x) imm16 in
  let sum = uresize a 17 +: uresize b 17 in
  let diff = uresize a 17 -: uresize b 17 in
  let sh = select b 4 0 in
  let shl_w = log_shift sll (uresize a 48) sh in
  let shr_w = log_shift srl (a @: zero 16) sh in
  let sh0 = sh ==:. 0 in
  let r =
    mux
      alu_op
      [ sel_bottom sum 16
      ; sel_bottom diff 16
      ; a &: b
      ; a |: b
      ; a ^: b
      ; sel_bottom shl_w 16
      ; select shr_w 31 16
      ; sel_bottom diff 16
      ]
  in
  let no_borrow = ~:(bit diff 16) in
  let c_new =
    mux
      alu_op
      [ bit sum 16
      ; no_borrow
      ; cur.c
      ; cur.c
      ; cur.c
      ; mux2 sh0 cur.c (bit shl_w 16)
      ; mux2 sh0 cur.c (bit shr_w 15)
      ; no_borrow
      ]
  in
  (* Pins. Side-set is applied last, so it wins over the instruction's own
     write to the same pin. *)
  let side_mask =
    let m3 = mux cfg.side_count (List.map [ 0; 1; 3; 7 ] ~f:(of_int ~width:3)) in
    rotl_dyn (uresize (mux2 ss_en m3 (zero 3)) 8) cfg.side_base
  in
  let side_val = rotl_dyn (uresize ss 8) cfg.side_base in
  let out_mask8 = rotl_dyn (sel_bottom mask_n 8) cfg.out_base in
  let out_val8 = rotl_dyn (sel_bottom out_b 8) cfg.out_base in
  let pc_adv = mux2 (cur.pc ==: cfg.wrap_top) cfg.wrap_bottom (cur.pc +:. 1) in
  let open Always in
  let nx = Ctx.map cur ~f:(fun s -> Variable.wire ~default:s) in
  let wire0 w = Variable.wire ~default:(zero w) in
  let pins_w = Variable.wire ~default:cur.pins_out in
  let tx_pop = wire0 1 in
  let rx_push = wire0 1 in
  let rx_data = Variable.wire ~default:cur.isr in
  let flag_set = wire0 8 in
  let flag_clr = wire0 8 in
  let irq_set = wire0 1 in
  let irq_code = wire0 8 in
  let overflow_set = wire0 1 in
  let lc = Lane_cmd.map Lane_cmd.port_widths ~f:wire0 in
  let set_kind = select instr 17 16 in
  let set_mask = select instr 15 8 in
  let set_val = select instr 7 0 in
  let decrement =
    [ when_ (cond ==:. cond_x_dec) [ nx.x <-- cur.x -:. 1 ]
    ; when_ (cond ==:. cond_y_dec) [ nx.y <-- cur.y -:. 1 ]
    ]
  in
  let case o body = of_int ~width:5 o, body in
  let execute =
    [ nx.stalled <--. 0
    ; nx.ldst <--. 0
    ; nx.delay <-- delay
    ; nx.pc <-- pc_adv
    ; switch
        op
        ([ case op_jmp (decrement @ [ when_ cond_true [ nx.pc <-- addr ] ])
         ; case
             op_call
             (decrement
              @ [ when_
                    cond_true
                    [ if_ (cur.sp ==:. 0) [ nx.stk0 <-- pc_adv ] [ nx.stk1 <-- pc_adv ]
                    ; nx.sp <-- cur.sp +:. 1
                    ; nx.pc <-- addr
                    ]
                ])
         ; case
             op_ret
             (decrement
              @ [ when_
                    cond_true
                    [ nx.pc <-- mux2 (cur.sp ==:. 2) cur.stk1 cur.stk0
                    ; nx.sp <-- cur.sp -:. 1
                    ]
                ])
         ; case
             op_wait
             [ when_
                 (wait_src ==:. wait_flag &: consume)
                 [ if_
                     pol
                     [ flag_clr <-- binary_to_onehot widx ]
                     [ flag_set <-- binary_to_onehot widx ]
                 ]
             ]
         ; case
             op_set
             [ switch
                 set_kind
                 [ of_int ~width:2 0, [ pins_w <-- merge ~old:cur.pins_out ~mask:set_mask set_val ]
                 ; of_int ~width:2 1, [ nx.pins_oe <-- merge ~old:cur.pins_oe ~mask:set_mask set_val ]
                 ; of_int ~width:2 2, [ nx.x <-- imm16 ]
                 ; of_int ~width:2 3, [ nx.y <-- imm16 ]
                 ]
             ]
         ; case
             op_out
             [ nx.osr <-- osr_out
             ; nx.osr_bits <-- obits_out
             ; when_ needs_pull [ tx_pop <--. 1 ]
             ; switch
                 out_dst
                 [ of_int ~width:3 out_pins, [ pins_w <-- merge ~old:cur.pins_out ~mask:out_mask8 out_val8 ]
                 ; of_int ~width:3 out_pindirs, [ nx.pins_oe <-- merge ~old:cur.pins_oe ~mask:out_mask8 out_val8 ]
                 ; of_int ~width:3 out_x, [ nx.x <-- sel_bottom out_b 16 ]
                 ; of_int ~width:3 out_y, [ nx.y <-- sel_bottom out_b 16 ]
                 ; of_int ~width:3 out_lane, [ lc.tx_push <--. 1; lc.tx_n <-- n; lc.tx_data <-- out_b ]
                 ; of_int ~width:3 out_pc, [ nx.pc <-- sel_bottom out_b 10 ]
                 ; of_int ~width:3 out_isr, [ nx.isr <-- out_b; nx.isr_bits <-- n ]
                 ]
             ]
         ; case
             op_in
             [ if_
                 autopush_hit
                 [ rx_push <--. 1
                 ; rx_data <-- isr_in
                 ; nx.isr <--. 0
                 ; nx.isr_bits <--. 0
                 ]
                 [ nx.isr <-- isr_in; nx.isr_bits <-- ibits_in ]
             ; when_ (in_src ==:. in_lane) [ lc.rx_take <--. 1; lc.rx_n <-- n ]
             ]
         ; case
             op_mov
             [ switch
                 mov_dst
                 [ of_int ~width:4 mov_dst_pins, [ pins_w <-- mov_fit 8 ]
                 ; of_int ~width:4 mov_dst_pindirs, [ nx.pins_oe <-- mov_fit 8 ]
                 ; of_int ~width:4 mov_dst_x, [ nx.x <-- mov_fit 16 ]
                 ; of_int ~width:4 mov_dst_y, [ nx.y <-- mov_fit 16 ]
                 ; of_int ~width:4 mov_dst_isr, [ nx.isr <-- mov_fit 32; nx.isr_bits <--. 0 ]
                 ; of_int ~width:4 mov_dst_osr, [ nx.osr <-- mov_fit 32; nx.osr_bits <--. 32 ]
                 ; of_int ~width:4 mov_dst_pc, [ nx.pc <-- mov_fit 10 ]
                 ; of_int ~width:4 mov_dst_tmo, [ nx.tmo <-- mov_fit 16 ]
                 ; of_int ~width:4 mov_dst_lsel, [ nx.lsel <-- mov_fit 1 ]
                 ]
             ]
         ; case
             op_pull
             [ if_
                 tx_empty
                 [ nx.osr_bits <--. 0 ]
                 [ tx_pop <--. 1; nx.osr <-- pulled; nx.osr_bits <-- pull_bits ]
             ]
         ; case
             op_push
             [ if_ rx_full [ overflow_set <--. 1 ] [ rx_push <--. 1 ]
             ; nx.isr <--. 0
             ; nx.isr_bits <--. 0
             ]
         ; case
             op_lane
             [ switch
                 lane_sub
                 [ of_int ~width:3 lane_sel, [ nx.lsel <-- bit instr 0 ]
                 ; of_int ~width:3 lane_mode, [ lc.mode_we <--. 1; lc.mode <-- select instr 14 0 ]
                 ; of_int ~width:3 lane_crc_reset, [ lc.crc_reset <-- select instr 2 0 ]
                 ; of_int ~width:3 lane_crc_emit, [ lc.crc_emit <--. 1 ]
                 ; of_int ~width:3 lane_line, [ lc.line_we <--. 1; lc.line <-- select instr 1 0 ]
                 ; of_int ~width:3 lane_rx_arm, [ lc.rx_arm <--. 1 ]
                 ]
             ]
         ; case
             op_evt
             [ switch
                 evt_action
                 [ of_int ~width:2 evt_sig, [ flag_set <-- select instr 7 0 ]
                 ; of_int ~width:2 evt_clr, [ flag_clr <-- select instr 7 0 ]
                 ; of_int ~width:2 evt_irq, [ irq_set <--. 1; irq_code <-- select instr 7 0 ]
                 ]
             ]
         ; case
             op_halt
             [ nx.state <--. state_halted; nx.pc <-- cur.pc; nx.delay <--. 0 ]
         ; (* Completion ticks. The increment comes first, so a loaded value
              wins over it (isa.md 4.7). *)
           case
             op_ld
             [ when_ inc_x [ nx.x <-- cur.x +:. 1 ]
             ; when_ inc_y [ nx.y <-- cur.y +:. 1 ]
             ; switch
                 mem_reg
                 [ of_int ~width:3 mem_x, [ nx.x <-- sel_bottom ld_word 16 ]
                 ; of_int ~width:3 mem_y, [ nx.y <-- sel_bottom ld_word 16 ]
                 ; ( of_int ~width:3 mem_xy
                   , [ nx.x <-- sel_bottom ld_word 16; nx.y <-- select ld_word 31 16 ] )
                 ; of_int ~width:3 mem_osr, [ nx.osr <-- ld_word; nx.osr_bits <--. 32 ]
                 ; of_int ~width:3 mem_isr, [ nx.isr <-- ld_word; nx.isr_bits <--. 32 ]
                 ; of_int ~width:3 ld_pc, [ nx.pc <-- sel_bottom ld_word 10 ]
                 ]
             ]
         ; case
             op_st
             [ when_ inc_x [ nx.x <-- cur.x +:. 1 ]; when_ inc_y [ nx.y <-- cur.y +:. 1 ] ]
         ]
         @ List.map
             [ op_add; op_sub; op_and; op_or; op_xor; op_shl; op_shr; op_cmp ]
             ~f:(fun o ->
               case
                 o
                 ([ nx.z <-- (r ==:. 0); nx.c <-- c_new ]
                  @
                  if o = op_cmp
                  then []
                  else [ if_ alu_y [ nx.y <-- r ] [ nx.x <-- r ] ])))
    ]
  in
  (* Start loads the reset state but keeps the pin values and output
     enables, so a restart never glitches a live bus (R17). *)
  let reset_ctx =
    Ctx.map2 nx Ctx.port_widths ~f:(fun v w -> v <-- zero w)
    |> Ctx.to_list
    |> fun l ->
    l
    @ [ nx.pc <-- cfg.entry
      ; nx.state <--. state_running
      ; nx.pins_out <-- cur.pins_out
      ; nx.pins_oe <-- cur.pins_oe
      ]
  in
  compile
    [ if_
        cmd_start
        reset_ctx
        [ if_
            cmd_stop
            [ nx.state <--. state_stopped ]
            [ if_
                cmd_resume
                [ nx.state <--. state_running; nx.acc <--. 0 ]
                [ when_ running [ nx.acc <-- acc_next ]
                ; when_
                    tick
                    [ if_
                        in_delay
                        [ nx.delay <-- cur.delay -:. 1; nx.prev_in <-- sample ]
                        [ if_
                            (illegal |: stack_err)
                            [ nx.state
                              <-- mux2 illegal (of_int ~width:3 state_illegal) (of_int ~width:3 state_stack)
                            ]
                            [ nx.prev_in <-- sample
                            ; nx.pins_out <-- merge ~old:pins_w.value ~mask:side_mask side_val
                            ; when_ (is op_wait &: tmo_en) [ nx.t <-- timeout ]
                            ; if_
                                stall
                                [ nx.stalled <--. 1
                                ; when_
                                    (is op_wait)
                                    [ when_ (wait_src ==:. wait_ticks) [ nx.wcnt <-- remaining -:. 1 ]
                                    ; when_ tmo_en [ nx.tcnt <-- tc -:. 1 ]
                                    ]
                                ; (* LD or ST issue tick *)
                                  when_
                                    is_mem
                                    [ nx.ldst <--. 1
                                    ; nx.macc <--. 1
                                    ; nx.mop <-- select instr 31 12
                                    ; nx.maddr <-- mem_index +: addr
                                    ; nx.tcnt <-- select st_val 31 16
                                    ; nx.wcnt <-- select st_val 15 0
                                    ]
                                ]
                                execute
                            ]
                        ]
                    ]
                ]
            ]
        ]
    ];
  let v (x : Variable.t) = x.value in
  let halt_err = illegal |: stack_err in
  { next = Ctx.map nx ~f:v
  ; tick
  ; issue = ex &: ~:(cur.stalled)
  ; retire = ex &: ~:halt_err &: ~:stall
  ; tx_pop = v tx_pop
  ; rx_push = v rx_push
  ; rx_data = v rx_data
  ; flag_set = v flag_set
  ; flag_clr = v flag_clr
  ; irq_set = v irq_set
  ; irq_code = v irq_code
  ; overflow_set = v overflow_set
  ; lane_cmd = { (Lane_cmd.map lc ~f:v) with lane = cur.lsel }
  }
;;
