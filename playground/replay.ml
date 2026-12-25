(* The reference for chip.js: Hardcaml's own simulator on the same inputs.
   Reads two bytes per clock (ui_in, uio_in) and writes three (uo_out, uio_out, uio_oe). *)

open Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Chip.I) (Chip.O)

let () =
  let sim = Sim.create (Chip.create ~memory:Behavioral) in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs ~clock_edge:After sim in
  let levels = Array.init 256 (fun x -> Bits.of_int ~width:8 x) in
  i.ena := Bits.vdd;
  i.ui_in := levels.(128);
  i.uio_in := levels.(0);
  i.rst_n := Bits.gnd;
  for _ = 1 to 4 do Cyclesim.cycle sim done;
  Cyclesim.reset sim;
  i.rst_n := Bits.vdd;
  for _ = 1 to 8 do Cyclesim.cycle sim done;
  set_binary_mode_in stdin true;
  set_binary_mode_out stdout true;
  try
    while true do
      i.ui_in := levels.(input_byte stdin);
      i.uio_in := levels.(input_byte stdin);
      Cyclesim.cycle sim;
      List.iter (fun b -> output_byte stdout (Bits.to_int !b)) [ o.uo_out; o.uio_out; o.uio_oe ]
    done
  with End_of_file -> ()
;;
