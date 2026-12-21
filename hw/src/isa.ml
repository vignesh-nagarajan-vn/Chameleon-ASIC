(* Encoding constants for Chameleon ISA v1 (docs/isa.md section 3 and 4).

   The RTL and the RTL's own tests use these names. The verification agent's
   Python model is written separately from the spec and never imports this. *)

(* Opcodes, bits 31:27 *)
let op_nop = 0
let op_jmp = 1
let op_call = 2
let op_ret = 3
let op_wait = 4
let op_set = 5
let op_out = 6
let op_in = 7
let op_mov = 8
let op_pull = 9
let op_push = 10
let op_lane = 11
let op_evt = 12
let op_ld = 13
let op_st = 14
let op_add = 16
let op_sub = 17
let op_and = 18
let op_or = 19
let op_xor = 20
let op_shl = 21
let op_shr = 22
let op_cmp = 23
let op_halt = 30

(* Conditions, bits 17:13 of JMP, CALL and RET *)
let cond_always = 0
let cond_not_x = 1
let cond_x_dec = 2
let cond_not_y = 3
let cond_y_dec = 4
let cond_x_ne_y = 5
let cond_pin = 6
let cond_not_pin = 7
let cond_osre = 8
let cond_not_osre = 9
let cond_z = 10
let cond_not_z = 11
let cond_c = 12
let cond_not_c = 13
let cond_t = 14
let cond_not_t = 15
let cond_flag = 16
let cond_not_flag = 17
let cond_lane = 18
let cond_not_lane = 19
let cond_txe = 20
let cond_rxf = 21
let num_conds = 22

(* OUT destinations and IN sources, bits 17:15 *)
let out_pins = 0
let out_pindirs = 1
let out_x = 2
let out_y = 3
let out_null = 4
let out_lane = 5
let out_pc = 6
let out_isr = 7
let in_pins = 0
let in_x = 1
let in_y = 2
let in_null = 3
let in_lane = 4
let in_crc = 5
let in_osr = 6
let in_cycles = 7

(* MOV destinations (17:14), sources (13:10), operations (9:8) *)
let mov_dst_pins = 0
let mov_dst_pindirs = 1
let mov_dst_x = 2
let mov_dst_y = 3
let mov_dst_isr = 4
let mov_dst_osr = 5
let mov_dst_pc = 6
let mov_dst_tmo = 7
let mov_dst_lsel = 8
let mov_src_pins = 0
let mov_src_x = 1
let mov_src_y = 2
let mov_src_null = 3
let mov_src_isr = 4
let mov_src_osr = 5
let mov_src_status = 6
let mov_src_cycles = 7
let mov_src_lane = 8
let mov_op_none = 0
let mov_op_invert = 1
let mov_op_reverse = 2

(* WAIT sources, bits 15:12 *)
let wait_pin = 0
let wait_edge = 1
let wait_pattern = 2
let wait_flag = 3
let wait_lane = 4
let wait_ticks = 5

(* LANE sub-operations, bits 17:15 *)
let lane_sel = 0
let lane_mode = 1
let lane_crc_reset = 2
let lane_crc_emit = 3
let lane_line = 4
let lane_rx_arm = 5

(* LD and ST (v1.4, isa.md 4.7): registers 17:15, base 14:13, inc 12 *)
let mem_x = 0
let mem_y = 1
let mem_xy = 2
let mem_osr = 3
let mem_isr = 4
let ld_pc = 5
let st_pins = 5
let st_cycles = 6
let base_abs = 0
let base_x = 1
let base_y = 2

(* EVT actions, bits 17:16 *)
let evt_sig = 0
let evt_clr = 1
let evt_irq = 2

(* Engine run states, as reported in STATUS[2:0] (architecture.md section 3.2) *)
let state_stopped = 0
let state_running = 1
let state_halted = 2
let state_illegal = 3
let state_stack = 4
