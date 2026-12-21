(* One lane: TX queue, CRC, bit stuffer, line codec, DPLL, sync matcher and
   RX buffer (docs/architecture.md section 4; provisional details in 4.5).

   The lane runs every clock. Engine commands arrive as single-clock strobes
   on [cmd], already gated to this lane. Status values are registers, so an
   engine sees a lane event from the next clock. *)

open! Core
open Hardcaml
open Signal

(* Lane config addresses (architecture.md section 3.1). *)
let addr_ldiv = 0
let addr_crc_poly = 1
let addr_crc_init = 2
let addr_crc_xorout = 3
let addr_crc_residue = 4
let addr_ctrl = 5
let addr_sync = 6

(* CRC preset B (v1.4, D-28): the same layout as preset A's 1 to 4, and
   width and output reflection in 12. *)
let addr_crc_b = 8
let addr_crc_poly_b = 8
let addr_crc_init_b = 9
let addr_crc_xorout_b = 10
let addr_crc_residue_b = 11
let addr_crc_ctrl_b = 12

(* MODE bits (architecture.md section 4.2). *)
let mode_tx_en = 0
let mode_rx_en = 1
let mode_crc_tx = 2
let mode_crc_rx = 3
let mode_stuff = 4
let mode_diff = 7
let mode_sync = 8
let mode_loop = 9
let mode_rx_inv = 10
let mode_tx_inv = 11
let codec_nrz = 0
let codec_nrzi = 1
let codec_man_ieee = 2
let codec_man_thomas = 3

(* Line states (isa.md, LANE line). *)
let line_normal = 0
let line_se0 = 1
let line_idle = 2
let line_active = 3

(* Status bits (architecture.md section 4.3). *)
let st_tx_idle = 0
let st_tx_ready = 1
let st_rx_avail = 2
let st_sync = 3
let st_se0 = 4
let st_rx_idle = 5
let st_stuff_err = 6
let st_crc_ok = 7

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; cfg_we : 'a
    ; cfg_addr : 'a [@bits 4]
    ; cfg_data : 'a [@bits 32]
    ; cmd : 'a Engine.Lane_cmd.t [@rtlprefix "cmd_"]
    ; rx_p : 'a
    ; rx_n : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { status : 'a Engine.Lane_status.t [@rtlprefix "st_"]
    ; tx_p : 'a
    ; tx_n : 'a
    ; tx_oe : 'a
    }
  [@@deriving hardcaml]
end

let sat_inc4 v = mux2 (v ==:. 15) v (v +:. 1)

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~reset:i.clear () in
  let spec_to v w = Reg_spec.override spec ~reset_to:(of_int ~width:w v) in
  let c = i.cmd in
  (* Host-written parameters. *)
  let cfg_reg ?(reset = 0) addr width =
    reg
      (spec_to reset width)
      ~enable:(i.cfg_we &: (i.cfg_addr ==:. addr))
      (select i.cfg_data (width - 1) 0)
  in
  let ldiv = cfg_reg ~reset:0x200 addr_ldiv 24 in
  let ctrl = cfg_reg addr_ctrl 24 in
  let sync = cfg_reg addr_sync 32 in
  (* CRC presets A and B (isa.md 4.5). Each direction picks one with its
     select bit: [preset sel] is B's parameters when [sel] is 1. *)
  let preset_a =
    ( cfg_reg addr_crc_poly 32
    , cfg_reg addr_crc_init 32
    , cfg_reg addr_crc_xorout 32
    , cfg_reg addr_crc_residue 32
    , select ctrl 5 0 )
  in
  let preset_b =
    ( cfg_reg addr_crc_poly_b 32
    , cfg_reg addr_crc_init_b 32
    , cfg_reg addr_crc_xorout_b 32
    , cfg_reg addr_crc_residue_b 32
    , cfg_reg addr_crc_ctrl_b 6 )
  in
  let preset sel =
    let pa, ia, xa, ra, ca = preset_a in
    let pb, ib, xb, rb, cb = preset_b in
    let m a b = mux2 sel b a in
    m pa pb, m ia ib, m xa xb, m ra rb, m ca cb
  in
  let stuff_n = select ctrl 11 8 in
  let stuff_kind = select ctrl 13 12 in
  let idle_bits = select ctrl 23 16 in
  let sync_pat = select sync 15 0 in
  let sync_mask = select sync 31 16 in
  let ldiv_e = mux2 (ldiv <:. 0x200) (of_int ~width:24 0x200) ldiv in
  (* Engine-written state. *)
  let mode = reg spec ~enable:c.mode_we c.mode in
  let line_q = reg spec ~enable:c.line_we c.line in
  let tx_en = bit mode mode_tx_en in
  let rx_en = bit mode mode_rx_en in
  let crc_tx_on = bit mode mode_crc_tx in
  let crc_rx_on = bit mode mode_crc_rx in
  let stuff_on = bit mode mode_stuff in
  let codec = select mode 6 5 in
  let diff = bit mode mode_diff in
  let sync_on = bit mode mode_sync in
  let loop = bit mode mode_loop in
  let rx_inv = bit mode mode_rx_inv in
  let tx_inv = bit mode mode_tx_inv in
  (* A run of identical bits ending in [last] is of the counted kind. *)
  let counted last = mux stuff_kind [ last; ~:last; vdd; vdd ] in
  let stuff_due cnt last = (stuff_n <>:. 0) &: (cnt ==: stuff_n) &: counted last in
  let crc_step ~poly crc b =
    let fb = msb crc ^: b in
    sll crc 1 ^: mux2 fb poly (zero 32)
  in
  let open Always in
  let r ?(reset = 0) w = Variable.reg ~width:w (spec_to reset w) in
  (* ---------------- TX ---------------- *)
  let q = r 32 in
  let ql0 = r 32 in
  let ql1 = r 32 in
  let qs = r 32 in
  let qcnt = r 6 in
  let acc = r 24 in
  let half = r 1 in
  let sec_p = r 1 in
  let sec_n = r 1 in
  let busy = r 1 in
  let stuff_pend = r 1 in
  let run_last = r 1 in
  let run_cnt = r 4 in
  let nrzi = r ~reset:1 1 in
  let crc_tx = r 32 in
  let feed_on = r ~reset:1 1 in
  let emit_pend = r 1 in
  let emit_pos = r 6 in
  let emit_stuff = r 1 in
  let emitting = r 1 in
  let emit_left = r 5 in
  (* Bits of the CRC already sent: the register is not shifted, so it still
     holds the CRC after the emit (B-02, architecture.md 4.5). *)
  let emit_idx = r 5 in
  let qf = r 32 in (* reset marks: load the CRC init before this bit *)
  let qfp = r 32 in (* the preset select of each reset mark *)
  let rst_next = r 1 in
  let rst_preset = r 1 in (* select of the pending TX reset; the last wins *)
  let tx_sel = r 1 in (* preset of the TX CRC *)
  let out_p = r 1 in
  let out_n = r 1 in
  let out_oe = r 1 in
  let tick = tx_en &: (select acc.value 23 8 ==:. 0) in
  let man = bit codec 1 in
  let sym_start = tick &: (~:man |: ~:(half.value)) in
  let second = tick &: man &: half.value in
  let emit_head = emit_pend.value &: (emit_pos.value ==:. 0) in
  let take_stuff = stuff_pend.value in
  let take_emit = ~:take_stuff &: emitting.value in
  let take_emit_start = ~:take_stuff &: ~:(emitting.value) &: emit_head in
  let take_pop =
    ~:take_stuff &: ~:(emitting.value) &: ~:emit_head &: (qcnt.value <>:. 0)
  in
  let pop = sym_start &: take_pop in
  let rst_apply = pop &: lsb qf.value in
  (* A reset mark at the head brings its preset with it. *)
  let poly_t, init_t, xorout_t, _, ctrl_t = preset (mux2 rst_apply (lsb qfp.value) tx_sel.value) in
  let crc_w_t = select ctrl_t 4 0 in
  let head_line = concat_msb [ lsb ql1.value; lsb ql0.value ] in
  let head_forced = head_line <>:. line_normal in
  let sym_data = take_stuff |: take_emit |: take_emit_start |: (take_pop &: ~:head_forced) in
  let emit_v = crc_tx.value ^: xorout_t in
  let sym_bit =
    mux2
      take_stuff
      ~:(run_last.value)
      (mux2
         take_emit
         (mux ~:(emit_idx.value) (bits_lsb emit_v))
         (mux2 take_emit_start (msb emit_v) (lsb q.value)))
  in
  let sym_stuffable = mux2 take_pop (lsb qs.value) emit_stuff.value in
  (* State shown when the symbol is not a data bit. *)
  let forced = mux2 take_pop head_line line_q in
  let se0 = ~:sym_data &: (forced ==:. line_se0) in
  let nd_level = ~:(forced ==:. line_active) in
  let nrzi_level = nrzi.value ^: ~:sym_bit in
  let l1 = mux codec [ sym_bit; nrzi_level; ~:sym_bit; sym_bit ] in
  let l2 = mux codec [ sym_bit; nrzi_level; sym_bit; ~:sym_bit ] in
  let lev1 = mux2 sym_data l1 nd_level in
  let lev2 = mux2 sym_data l2 nd_level in
  let pin_p lev = ~:se0 &: (lev ^: tx_inv) in
  let pin_n lev = ~:se0 &: diff &: ~:(lev ^: tx_inv) in
  let sym_oe = sym_data |: (forced <>:. line_normal) in
  (* Stuff run after a data bit. *)
  let run_same = sym_bit ==: run_last.value in
  let run_next = mux2 run_same (sat_inc4 run_cnt.value) (of_int ~width:4 1) in
  (* CRC update when the symbol is not part of an emitted CRC. *)
  let crc_base = mux2 rst_apply init_t crc_tx.value in
  let crc_fed = take_pop &: ~:head_forced &: crc_tx_on &: (feed_on.value |: lsb qf.value) in
  (* Queue: pop at the boundary, push from the engine in the same clock. *)
  let base = qcnt.value -: uresize pop 6 in
  let low_mask = ~:(log_shift sll (ones 32) c.tx_n) in
  let ins_mask = log_shift sll low_mask base in
  let ins_data = log_shift sll (c.tx_data &: low_mask) base in
  let shift1 v = mux2 pop (srl v 1) v in
  let push_if cond v = mux2 (c.tx_push &: cond) v (zero 32) in
  let dec_pos p = mux2 (pop &: (p <>:. 0)) (p -:. 1) p in
  let tx_logic =
    [ (* Bit clock. *)
      if_
        ~:tx_en
        [ acc <--. 0 ]
        [ if_
            tick
            [ acc <-- acc.value +: ldiv_e -:. 0x100 ]
            [ acc <-- acc.value -:. 0x100 ]
        ]
    ; q <-- (shift1 q.value |: push_if vdd ins_data)
    ; ql0 <-- (shift1 ql0.value |: push_if (bit line_q 0) ins_mask)
    ; ql1 <-- (shift1 ql1.value |: push_if (bit line_q 1) ins_mask)
    ; qs <-- (shift1 qs.value |: push_if stuff_on ins_mask)
    ; qf <-- (shift1 qf.value |: push_if rst_next.value (ins_mask &: ~:(sll ins_mask 1)))
    ; qfp
      <-- (shift1 qfp.value
           |: push_if (rst_next.value &: rst_preset.value) (ins_mask &: ~:(sll ins_mask 1)))
    ; when_ rst_apply [ tx_sel <-- lsb qfp.value ]
    ; when_ c.tx_push [ rst_next <--. 0 ]
    ; qcnt <-- base +: mux2 c.tx_push c.tx_n (zero 6)
    ; emit_pos <-- dec_pos emit_pos.value
    ; if_
        ~:tx_en
        [ out_p <-- ~:tx_inv; out_n <-- (diff &: tx_inv); out_oe <--. 0; half <--. 0 ]
        [ when_
            sym_start
            [ out_p <-- pin_p lev1
            ; out_n <-- pin_n lev1
            ; out_oe <-- sym_oe
            ; sec_p <-- pin_p lev2
            ; sec_n <-- pin_n lev2
            ; half <-- man
            ; busy <-- (take_stuff |: take_emit |: take_emit_start |: take_pop)
            ; nrzi <-- mux2 sym_data nrzi_level nd_level
            ; (* Stuffing. *)
              if_
                take_stuff
                [ run_last <-- sym_bit; run_cnt <--. 1; stuff_pend <--. 0 ]
                [ if_
                    (sym_data &: sym_stuffable)
                    [ run_last <-- sym_bit
                    ; run_cnt <-- run_next
                    ; stuff_pend <-- stuff_due run_next sym_bit
                    ]
                    [ run_cnt <--. 0; stuff_pend <--. 0 ]
                ]
            ; (* CRC. *)
              if_
                take_emit
                [ emit_idx <-- emit_idx.value +:. 1
                ; emit_left <-- emit_left.value -:. 1
                ; emitting <-- (emit_left.value <>:. 1)
                ]
              @@ elif
                   take_emit_start
                   [ emit_idx <--. 1
                   ; emit_pend <--. 0
                   ; feed_on <--. 0
                   ; emit_left <-- crc_w_t -:. 1
                   ; emitting <-- (crc_w_t <>:. 1)
                   ]
                   [ crc_tx <-- mux2 crc_fed (crc_step ~poly:poly_t crc_base (lsb q.value)) crc_base
                   ; when_ rst_apply [ feed_on <--. 1 ]
                   ]
            ]
        ; when_ second [ out_p <-- sec_p.value; out_n <-- sec_n.value; half <--. 0 ]
        ]
    ; (* Engine commands (after the boundary logic, so they win). *)
      when_ (bit c.crc_reset 0) [ rst_next <--. 1; rst_preset <-- bit c.crc_reset 2 ]
    ; when_ c.crc_emit [ emit_pend <--. 1; emit_pos <-- base; emit_stuff <-- stuff_on ]
    ]
  in
  (* ---------------- RX ---------------- *)
  let line_p = mux2 loop out_p.value i.rx_p in
  let line_n = mux2 loop out_n.value i.rx_n in
  let level = line_p ^: rx_inv in
  let se0_in = diff &: ~:line_p &: ~:line_n in
  let prev = reg (spec_to 1 1) level in
  let edge = level ^: prev in
  let ph = r 24 in
  let idle_cnt = r ~reset:255 8 in
  let nrzi_prev = r ~reset:1 1 in
  let mh_have = r 1 in
  let mh_first = r 1 in
  let sr = r 16 in
  let sr_valid = r 16 in (* positions holding bits received since rx arm *)
  let armed = r 1 in
  let synced = r 1 in
  let dlast = r 1 in
  let dcnt = r 4 in
  let stuff_err = r 1 in
  let crc_rx = r 32 in
  let buf = r 32 in
  let bcnt = r 6 in
  let ph_int = select ph.value 23 8 in
  let period = select ldiv_e 23 8 in
  let half_int = uresize (select ldiv_e 23 9) 16 in
  let quarter = uresize (select ldiv_e 23 10) 16 in
  let rx_idle = idle_cnt.value >=: idle_bits in
  let in_window = (ph_int <: quarter) |: (ph_int >=: (period -: quarter)) in
  let accept = rx_en &: edge &: (rx_idle |: in_window) in
  let boundary = rx_en &: ~:accept &: (ph_int ==:. 0) in
  let sample = rx_en &: ~:accept &: (ph_int ==: half_int) in
  let man_differ = level ^: mh_first.value in
  let rbit_v = sample &: mux2 man mh_have.value vdd &: mux2 man man_differ vdd in
  let rbit = mux codec [ level; ~:(level ^: nrzi_prev.value); ~:(mh_first.value); mh_first.value ] in
  let sr_next = concat_msb [ select sr.value 14 0; rbit ] in
  let valid_next = concat_msb [ select sr_valid.value 14 0; vdd ] in
  let sync_hit = ((sr_next ^: sync_pat) &: sync_mask) ==:. 0 &: ((sync_mask &: ~:valid_next) ==:. 0) in
  let searching = armed.value &: ~:(synced.value) &: sync_on in
  let accepting = armed.value &: synced.value in
  let d_same = rbit ==: dlast.value in
  let d_next = mux2 d_same (sat_inc4 dcnt.value) (of_int ~width:4 1) in
  let is_stuff = stuff_on &: stuff_due dcnt.value dlast.value in
  let data_bit = rbit_v &: accepting &: ~:is_stuff in
  let take = c.rx_take in
  let cnt_after = bcnt.value -: mux2 take c.rx_n (zero 6) in
  let store = data_bit &: (cnt_after <:. 32) in
  (* The RX select changes at once, with the RX reset, before this clock's
     bit is fed. *)
  let rx_sel = r 1 in
  let rx_reset = bit c.crc_reset 1 in
  let poly_r, init_r, _, _, _ = preset (mux2 rx_reset (bit c.crc_reset 2) rx_sel.value) in
  let crc_rx_base = mux2 rx_reset init_r crc_rx.value in
  let rx_logic =
    [ if_
        ~:rx_en
        [ ph <--. 0 ]
        [ if_
            accept
            [ ph <-- ldiv_e -:. 0x100 ]
            [ if_
                boundary
                [ ph <-- ph.value +: ldiv_e -:. 0x100 ]
                [ ph <-- ph.value -:. 0x100 ]
            ]
        ]
    ; if_
        edge
        [ idle_cnt <--. 0 ]
        [ when_ (boundary &: (idle_cnt.value <>:. 255)) [ idle_cnt <-- idle_cnt.value +:. 1 ] ]
    ; when_
        sample
        [ nrzi_prev <-- level
        ; if_
            (mh_have.value &: man_differ)
            [ mh_have <--. 0 ]
            [ mh_first <-- level; mh_have <--. 1 ]
        ]
    ; when_ rbit_v [ sr <-- sr_next; sr_valid <-- valid_next ]
    ; when_
        (rbit_v &: searching &: sync_hit)
        [ synced <--. 1; dlast <-- rbit; dcnt <--. 1 ]
    ; when_
        (rbit_v &: accepting)
        [ dlast <-- rbit
        ; dcnt <-- d_next
        ; when_ (is_stuff &: d_same) [ stuff_err <--. 1 ]
        ]
    ; crc_rx
      <-- mux2 (data_bit &: crc_rx_on) (crc_step ~poly:poly_r crc_rx_base rbit) crc_rx_base
    ; when_ rx_reset [ rx_sel <-- bit c.crc_reset 2 ]
    ; buf
      <-- (mux2 take (log_shift srl buf.value c.rx_n) buf.value
          |: mux2 store (log_shift sll (uresize rbit 32) cnt_after) (zero 32))
    ; bcnt <-- cnt_after +: uresize store 6
    ; when_
        c.rx_arm
        [ armed <--. 1
        ; synced <-- ~:sync_on
        ; buf <--. 0
        ; bcnt <--. 0
        ; stuff_err <--. 0
        ; dcnt <--. 0
        ; mh_have <--. 0
        ; sr_valid <--. 0
        ]
    ]
  in
  compile (tx_logic @ rx_logic);
  (* ---------------- Status ---------------- *)
  let tx_idle =
    (qcnt.value ==:. 0)
    &: ~:(stuff_pend.value)
    &: ~:(emitting.value)
    &: ~:(emit_pend.value)
    &: ~:(busy.value)
  in
  let _, _, xorout_r, residue_r, ctrl_r = preset rx_sel.value in
  let crc_w_r = select ctrl_r 4 0 in
  let crc_v = crc_rx.value ^: xorout_r in
  let crc_read =
    mux2 (bit ctrl_r 5) (reverse crc_v) (log_shift srl crc_v (zero 5 -: crc_w_r))
  in
  let status = Array.create ~len:8 gnd in
  status.(st_tx_idle) <- tx_idle;
  status.(st_tx_ready) <- qcnt.value <=:. 24;
  status.(st_rx_avail) <- bcnt.value >=:. 8;
  status.(st_sync) <- synced.value;
  status.(st_se0) <- se0_in;
  status.(st_rx_idle) <- rx_idle;
  status.(st_stuff_err) <- stuff_err.value;
  status.(st_crc_ok) <- crc_rx.value ==: residue_r;
  { O.status =
      { Engine.Lane_status.status = concat_lsb (Array.to_list status)
      ; tx_room = of_int ~width:6 32 -: qcnt.value
      ; rx_count = bcnt.value
      ; rx_data = buf.value
      ; crc = crc_read
      ; crc_emit_ready = ~:(emit_pend.value) &: ~:(emitting.value)
      }
  ; tx_p = out_p.value
  ; tx_n = out_n.value
  ; tx_oe = out_oe.value
  }
;;
