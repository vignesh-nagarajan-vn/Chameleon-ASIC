(* A tiny instruction encoder for the RTL tests, written from docs/isa.md
   section 3 and 4. It is deliberately separate from the verification agent's
   Python assembler: if the two disagree, lockstep finds it. *)

open! Core
open Chameleon_hw.Isa

let enc ?(delay = 0) ?side op operands =
  assert (delay >= 0 && delay < 32);
  assert (operands >= 0 && operands < 1 lsl 18);
  let ss_en, ss =
    match side with
    | None -> 0, 0
    | Some v -> 1, v
  in
  (op lsl 27) lor (delay lsl 22) lor (ss_en lsl 21) lor (ss lsl 18) lor operands
;;

let nop ?delay ?side () = enc ?delay ?side op_nop 0
let halt ?delay ?side () = enc ?delay ?side op_halt 0

let flow op ?delay ?side ?(cond = cond_always) ?(idx = 0) addr =
  enc ?delay ?side op ((cond lsl 13) lor (idx lsl 10) lor addr)
;;

let jmp = flow op_jmp
let call = flow op_call
let ret ?delay ?side ?cond ?idx () = flow op_ret ?delay ?side ?cond ?idx 0

let set kind ?delay ?side v = enc ?delay ?side op_set ((kind lsl 16) lor v)
let set_pins ?delay ?side ~mask v = set 0 ?delay ?side ((mask lsl 8) lor v)
let set_pindirs ?delay ?side ~mask v = set 1 ?delay ?side ((mask lsl 8) lor v)
let set_x ?delay ?side v = set 2 ?delay ?side v
let set_y ?delay ?side v = set 3 ?delay ?side v

(* n = 32 is encoded as 0 *)
let n5 n = if n = 32 then 0 else n
let out ?delay ?side dst n = enc ?delay ?side op_out ((dst lsl 15) lor n5 n)
let in_ ?delay ?side src n = enc ?delay ?side op_in ((src lsl 15) lor n5 n)

let mov ?delay ?side ?(op = mov_op_none) dst src =
  enc ?delay ?side op_mov ((dst lsl 14) lor (src lsl 10) lor (op lsl 8))
;;

let pull ?delay ?side ?(block = true) () =
  enc ?delay ?side op_pull (if block then 1 lsl 17 else 0)
;;

let push ?delay ?side ?(block = true) () =
  enc ?delay ?side op_push (if block then 1 lsl 17 else 0)
;;

let lane ?delay ?side sub arg = enc ?delay ?side op_lane ((sub lsl 15) lor arg)
let evt ?delay ?side action mask = enc ?delay ?side op_evt ((action lsl 16) lor mask)

let wait ?delay ?side ?(timeout = false) ~pol src arg =
  enc
    ?delay
    ?side
    op_wait
    (((if timeout then 1 else 0) lsl 17)
     lor ((if pol then 1 else 0) lsl 16)
     lor (src lsl 12)
     lor arg)
;;

type alu_src =
  | Imm of int
  | X
  | Y

(* [dst_y]: false writes X, true writes Y *)
let alu op ?delay ?side ~dst_y src =
  let kind, v =
    match src with
    | Imm v -> 0, v
    | X -> 1, 0
    | Y -> 1, 1
  in
  enc ?delay ?side op (((if dst_y then 1 else 0) lsl 17) lor (kind lsl 16) lor v)
;;

(* LD and ST (v1.4, isa.md 4.7): [~base] is [base_abs], [base_x] or [base_y]. *)
let mem op ?delay ?side ?(inc = false) ?(base = base_abs) reg off =
  assert (off >= 0 && off < 1024);
  enc
    ?delay
    ?side
    op
    ((reg lsl 15) lor (base lsl 13) lor ((if inc then 1 else 0) lsl 12) lor off)
;;

let ld = mem op_ld
let st = mem op_st
