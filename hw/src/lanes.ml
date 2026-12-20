(* The two lanes (decision D-16) with their host config port and the engine
   command bus. [Engine_block] drives one [Lane_cmd] bus for both lanes; its
   [lane] field picks the lane. *)

open! Core
open! Hardcaml
open! Signal
open Engine

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; lcfg_we : 'a
    ; lcfg_lane : 'a
    ; lcfg_addr : 'a [@bits 3]
    ; lcfg_data : 'a [@bits 32]
    ; cmd : 'a Lane_cmd.t [@rtlprefix "lc_"]
    ; rx_p : 'a [@bits 2]
    ; rx_n : 'a [@bits 2]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { lane0 : 'a Lane_status.t [@rtlprefix "ls0_"]
    ; lane1 : 'a Lane_status.t [@rtlprefix "ls1_"]
    ; tx_p : 'a [@bits 2]
    ; tx_n : 'a [@bits 2]
    ; tx_oe : 'a [@bits 2]
    }
  [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let one k =
    let sel = if k = 0 then ~:(i.cmd.lane) else i.cmd.lane in
    let lcfg_sel = if k = 0 then ~:(i.lcfg_lane) else i.lcfg_lane in
    Lane.create
      { Lane.I.clock = i.clock
      ; clear = i.clear
      ; cfg_we = i.lcfg_we &: lcfg_sel
      ; cfg_addr = i.lcfg_addr
      ; cfg_data = i.lcfg_data
      ; cmd = Lane_cmd.map i.cmd ~f:(fun s -> mux2 sel s (zero (width s)))
      ; rx_p = bit i.rx_p k
      ; rx_n = bit i.rx_n k
      }
  in
  let l0 = one 0 in
  let l1 = one 1 in
  { O.lane0 = l0.status
  ; lane1 = l1.status
  ; tx_p = concat_msb [ l1.tx_p; l0.tx_p ]
  ; tx_n = concat_msb [ l1.tx_n; l0.tx_n ]
  ; tx_oe = concat_msb [ l1.tx_oe; l0.tx_oe ]
  }
;;
