(* Two small protocols that a reader can follow by hand. *)

open! Core
open Judge

let nrz : Sheet.Code.t = { name = "nrz"; bits = 1; level = false; table = [ [ "0", 0; "1", 0 ] ] }

(* Eight bits, lowest first, a start and a stop bit, an even parity bit. The head is one
   character, 0x55 *)
let uart : Sheet.t =
  { name = "uart"
  ; chip_rate = 115200
  ; idle = 1
  ; gap = 20
  ; head = "01010101011"
  ; mark = 11
  ; max_run = 10
  ; code = nrz
  ; stuff = None
  ; wrap = Some { before = "0"; after = "1"; parity = Some Even }
  ; whiten = None
  ; fields = [ { bits = 8; order = Lsb; kind = Payload { max = 2; fixed = true } } ]
  }
;;

(* Manchester, a length and a CRC-4 *)
let small : Sheet.t =
  { name = "small"
  ; chip_rate = 100000
  ; idle = 0
  ; gap = 20
  ; head = "11100011"
  ; mark = 8
  ; max_run = 10
  ; code = { name = "manchester"; bits = 1; level = false; table = [ [ "01", 0; "10", 0 ] ] }
  ; stuff = None
  ; wrap = None
  ; whiten = None
  ; fields =
      [ { bits = 4; order = Msb; kind = Length { add = 0 } }
      ; { bits = 4; order = Msb; kind = Payload { max = 4; fixed = false } }
      ; { bits = 4
        ; order = Msb
        ; kind = Check { sum = Crc { poly = 0x3 }; init = 0; xorout = 0; start = 0 }
        }
      ]
  }
;;

(* USB: NRZI where a 0 makes an edge, a stuffed 0 after six ones *)
let usb : Sheet.t =
  { uart with
    name = "usb"
  ; head = "01010100"
  ; mark = 8
  ; code =
      { name = "nrzi"; bits = 1; level = true; table = [ [ "1", 1; "0", 0 ]; [ "0", 0; "1", 1 ] ] }
  ; stuff = Some { n = 6; kind = Ones }
  ; wrap = None
  }
;;
