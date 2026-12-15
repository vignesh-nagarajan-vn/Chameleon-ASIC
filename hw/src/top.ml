(* Tiny Tapeout top level: tt_um_vignesh_nagarajan_vn_chameleon.

   Gate G1 version. It wires the UART transmitter to the pins so the whole
   Hardcaml to GDS flow can be proven before the engines exist.

   Pins (temporary, G1 only):
     ui_in[0]   rising edge sends the byte on uio_in[7:0]
     uo_out[4]  UART TX, 115200 baud from the 60 MHz clock (TT convention pin)
     uo_out[0]  busy
     uio        inputs only (uio_oe = 0)

   Reset: rst_n is active low and passes through a 2-flop synchronizer. Every
   other register has a synchronous clear, because flops on silicon do not
   power up at a known value. *)

open! Core
open! Hardcaml
open! Signal

let module_name = "tt_um_vignesh_nagarajan_vn_chameleon"
let clock_hz = 60_000_000
let uart_baud = 115_200

(* 60 MHz / 115200 = 520.83, so 521 cycles per bit: 0.03% slow, far inside the
   roughly 2% a UART receiver tolerates. Engines will use a fractional divider. *)
let uart_divisor = (clock_hz + (uart_baud / 2)) / uart_baud

module I = struct
  type 'a t =
    { clk : 'a
    ; rst_n : 'a
    ; ena : 'a
    ; ui_in : 'a [@bits 8]
    ; uio_in : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { uo_out : 'a [@bits 8]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

(* Two flops for metastability. Used for reset and for asynchronous inputs. *)
let synchronize ~clock d =
  let spec = Reg_spec.create ~clock () in
  reg spec (reg spec d)
;;

let create (i : _ I.t) : _ O.t =
  let clock = i.clk in
  let clear = ~:(synchronize ~clock i.rst_n) in
  let spec = Reg_spec.create ~clock ~clear () in
  let send_level = synchronize ~clock (bit i.ui_in 0) in
  let send_prev = reg spec send_level in
  let start = send_level &: ~:send_prev in
  let data = reg spec ~enable:start i.uio_in in
  let uart =
    Uart_tx.create
      { Uart_tx.I.clock
      ; clear
      ; start = reg spec start
      ; data
      ; divisor = of_int ~width:16 uart_divisor
      }
  in
  let uo_out =
    concat_msb
      [ gnd; gnd; gnd; uart.tx; gnd; gnd; gnd; uart.busy ]
  in
  { O.uo_out; uio_out = zero 8; uio_oe = zero 8 }
;;
