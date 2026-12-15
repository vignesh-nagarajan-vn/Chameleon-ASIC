(* UART transmitter, 8N1, LSB first.

   This is the gate G1 "hello" block: it proves the Hardcaml to Verilog to GDS
   path. It is not part of the final architecture, where UART is a program
   running on an engine.

   Timing: [start] is sampled every cycle while idle. The cycle after [start],
   [tx] drops to the start bit. Each bit lasts [divisor] cycles. The frame is
   start bit, data bits 0 to 7, stop bit: 10 * divisor cycles in total. [busy]
   is high from the cycle after [start] until the stop bit ends. *)

open! Core
open! Hardcaml
open! Signal

module I = struct
  type 'a t =
    { clock : 'a
    ; clear : 'a
    ; start : 'a
    ; data : 'a [@bits 8]
    ; divisor : 'a [@bits 16] (* clock cycles per bit, at least 2 *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { tx : 'a
    ; busy : 'a
    }
  [@@deriving hardcaml]
end

let create (i : _ I.t) : _ O.t =
  let spec = Reg_spec.create ~clock:i.clock ~clear:i.clear () in
  let open Always in
  let busy = Variable.reg spec ~width:1 in
  (* The idle line is high, and [clear] forces registers to zero, so the
     register stores the inverted line level. *)
  let tx_n = Variable.reg spec ~width:1 in
  let count = Variable.reg spec ~width:16 in
  let bits_left = Variable.reg spec ~width:4 in
  (* Frame shift register, LSB first: start (0), data, stop (1). *)
  let frame = Variable.reg spec ~width:10 in
  compile
    [ if_
        busy.value
        [ if_
            (count.value ==:. 0)
            [ if_
                (bits_left.value ==:. 0)
                [ busy <--. 0; tx_n <--. 0 ]
                [ frame <-- srl frame.value 1
                ; tx_n <-- ~:(bit frame.value 1)
                ; bits_left <-- bits_left.value -:. 1
                ; count <-- i.divisor -:. 1
                ]
            ]
            [ count <-- count.value -:. 1 ]
        ]
        [ when_
            i.start
            [ frame <-- vdd @: i.data @: gnd
            ; tx_n <--. 1
            ; busy <--. 1
            ; bits_left <--. 9
            ; count <-- i.divisor -:. 1
            ]
        ]
    ];
  { O.tx = ~:(tx_n.value); busy = busy.value }
;;
