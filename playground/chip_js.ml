open Hardcaml
open Chameleon_hw
open Js_of_ocaml

module Sim = Cyclesim.With_interface (Chip.I) (Chip.O)

let create () =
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
  let tick ui =
    i.ui_in := levels.(ui);
    Cyclesim.cycle sim;
    Bits.to_int !(o.uo_out)
  in
  (* uo_out in bits 7:0, uio_out in 15:8, uio_oe in 23:16. The bidirectional
     pads read uio_in = 0: a bus model feeds the resolved lines back on ui_in. *)
  let step ui =
    i.ui_in := levels.(ui);
    Cyclesim.cycle sim;
    Bits.to_int !(o.uo_out)
    lor (Bits.to_int !(o.uio_out) lsl 8)
    lor (Bits.to_int !(o.uio_oe) lsl 16)
  in
  Js.Unsafe.obj
    [| "tick", Js.Unsafe.inject (Js.wrap_callback tick)
     ; "step", Js.Unsafe.inject (Js.wrap_callback step)
    |]

let () = Js.export "createChip" (Js.wrap_callback create)
