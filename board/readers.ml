(* readers.exe < sheets > readers.mjs

   The receivers of judge/, each a circuit that knows one protocol and nothing else,
   through the same backend as the chip of the virtual board. Each has a clock of its
   own, 16 times the rate of its protocol. *)

open! Core
open Hardcaml
open Judge
module C = Circuit.With_interface (Receiver.I) (Receiver.O)

let reader (sheet : Sheet.t) =
  let { Js_backend.body; set_input } =
    Js_backend.compile
      (C.create_exn ~name:"reader" (Receiver.create sheet))
      ~pads:(fun out ->
        let o name = (out name).(0) in
        sprintf
          "o=%s|(%s<<16)|(%s<<17)|(%s<<18)|(%s<<19);e=%s;"
          (o "value") (o "valid") (o "frame") (o "ok") (o "busy") (o "errors"))
  in
  printf
    {|READERS[%S]=heard=>{let o=0,e=0;
%s
reset();%sclock();%s
return(count,line)=>{%s
for(;count>0;count--){clock();if(o&196608)heard(o,e);}return o>>>19&1;};};
|}
    sheet.name
    body
    (set_input "clear" 0 "1")
    (set_input "clear" 0 "0")
    (set_input "line" 0 "line")
;;

let () =
  print_string
    {|// Generated from judge/src by board/readers.ml. Do not edit.
// READERS[name](heard) is a circuit that reads one protocol. Call it with a number of its own
// clocks and the level of the wire. heard(o, errors): o has a value in bits 0 to 15, and
// 1 << 16 if the value is new, 1 << 17 if a frame ended, 1 << 18 if nothing was wrong in it.
export const READERS={};
|};
  In_channel.input_lines In_channel.stdin
  |> List.iter ~f:(fun line -> reader (Sheet.t_of_sexp (Sexp.of_string line)))
;;
