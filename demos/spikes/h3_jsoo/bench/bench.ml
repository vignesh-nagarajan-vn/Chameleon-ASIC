(* G5 spike (H3): step the whole Chameleon chip (hw/src, read only) in
   Cyclesim, with the behavioral program memory, and report clocks per
   second. Built twice: native, and JavaScript through js_of_ocaml (run
   in Node). Cyclesim evaluates every node every cycle, so an idle chip
   costs the same as a busy one. *)

open! Core
open! Hardcaml
open Chameleon_hw
module Sim = Cyclesim.With_interface (Chip.I) (Chip.O)

let () =
  let n = if Array.length (Sys.get_argv ()) > 1 then Int.of_string (Sys.get_argv ()).(1) else 200_000 in
  let t_build = Stdlib.Sys.time () in
  let sim = Sim.create (Chip.create ~memory:Behavioral) in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let set r v = r := Bits.of_int ~width:(Bits.width !r) v in
  set i.ui_in 0x80;
  set i.ena 1;
  set i.rst_n 0;
  for _ = 1 to 4 do Cyclesim.cycle sim done;
  Cyclesim.reset sim;
  set i.rst_n 1;
  let t0 = Stdlib.Sys.time () in
  let acc = ref 0 in
  for c = 1 to n do
    if c % 40 = 0 then set i.uio_in (c / 40 land 3);
    Cyclesim.cycle sim;
    acc := !acc + Bits.to_int !(o.uo_out)
  done;
  let t1 = Stdlib.Sys.time () in
  let s = t1 -. t0 in
  printf "build %.2f s; %d clocks in %.2f s = %.0f clocks/s (%.0fx slower than 60 MHz) [%d]\n"
    (t0 -. t_build) n s (Float.of_int n /. s) (60e6 /. (Float.of_int n /. s)) (!acc land 1)
;;
