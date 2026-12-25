(* The chip as an ES module, through js_backend.ml. *)

open Hardcaml
open Chameleon_hw

let () =
  let module C = Circuit.With_interface (Chip.I) (Chip.O) in
  let circuit = C.create_exn ~name:"chip" (Chip.create ~memory:Behavioral) in
  let { Js_backend.body; set_input } =
    Js_backend.compile circuit ~pads:(fun out ->
      Printf.sprintf "o=%s|(%s<<8)|(%s<<16);" (out "uo_out").(0) (out "uio_out").(0) (out "uio_oe").(0))
  in
  print_string
    (String.concat "\n"
       [ "// Generated from hw/src by playground/to_js.ml. Do not edit."
       ; "// createChip() returns a chip after reset. step(ui_in, uio_in) runs one 60 MHz clock"
       ; "// and returns uo_out | uio_out << 8 | uio_oe << 16. uio_in is 0 when it is left out."
       ; "export function createChip(){"
       ; "let o=0;"
       ; body
         ^ Printf.sprintf
             "function step(ui,uio=0){%s%sclock();return o;}"
             (set_input "ui_in" 0 "ui")
             (set_input "uio_in" 0 "uio")
       ; set_input "ena" 0 "1"
       ; "for(let k=0;k<4;k++)step(128);"
       ; "reset();" ^ set_input "rst_n" 0 "1"
       ; "for(let k=0;k<8;k++)step(128);"
       ; "return {step};}"
       ; ""
       ])
;;
