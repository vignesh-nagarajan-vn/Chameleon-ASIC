(* Behavioral model of the 1024 x 32 program SRAM.

   It mirrors the single port of the IHP macro RM_IHPSG13_1P_1024x32_c2_bm_bist
   (A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, A_DOUT): one access per clock. A read in
   clock c drives [dout] from clock c + 1, and [dout] holds its value in clocks
   with no read. The engine block never reads and writes in the same clock.

   This model is for simulation only. In the chip it becomes the IHP macro,
   following TinyTapeout/ttihp-cmos5l-sram-example. *)

open! Core
open! Hardcaml
open! Signal

let words = 1024

module I = struct
  type 'a t =
    { clock : 'a
    ; men : 'a
    ; wen : 'a
    ; ren : 'a
    ; addr : 'a [@bits 10]
    ; din : 'a [@bits 32]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t = { dout : 'a [@bits 32] } [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let dout =
    Ram.create
      ~name:"prog_mem"
      ~collision_mode:Read_before_write
      ~size:words
      ~write_ports:
        [| { write_clock = i.clock
           ; write_address = i.addr
           ; write_enable = i.men &: i.wen
           ; write_data = i.din
           }
        |]
      ~read_ports:
        [| { read_clock = i.clock
           ; read_address = i.addr
           ; read_enable = i.men &: i.ren &: ~:(i.wen)
           }
        |]
      ()
  in
  { O.dout = dout.(0) }
;;
