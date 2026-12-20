(* Tiny Tapeout pin interface of tt_um_vignesh_nagarajan_vn_chameleon.

   The design behind these pins is the chip core in [Chip] (host SPI
   interface, register map, engine block and the SRAM macro). Gate G1 used a
   Hardcaml UART transmitter here ([Uart_tx], kept with its tests); the chip
   core replaced it on 2026-12-16.

   Reset: rst_n is active low and passes through a 2-flop synchronizer. Every
   other register has an asynchronous reset from it, because flops on silicon do not
   power up at a known value. *)

open! Core
open! Hardcaml
open! Signal

let module_name = "tt_um_vignesh_nagarajan_vn_chameleon"
let clock_hz = 60_000_000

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

(* Two flops for metastability, used for the reset. They have no reset of
   their own: they are the reset. *)
let synchronize ~clock d =
  let spec = Reg_spec.create ~clock () in
  reg spec (reg spec d)
;;
