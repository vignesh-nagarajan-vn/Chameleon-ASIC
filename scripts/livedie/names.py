#!/usr/bin/env python3
"""Which block of the Hardcaml source each register of src/chameleon.v belongs to, and what it is.

    names.py OUT.json

The Verilog has no names: every register is _1234. So this takes a copy of hw/, adds a few lines that note which
block made which signal, and prints the chip twice from the copy: once as it is, and once with those names. The
two differ only in the names, line by line, and the first has to be src/chameleon.v to the byte. hw/ itself is
not touched. Needs dune and Hardcaml, as scripts/gen.sh does."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

MARKS = '''open! Core
open! Hardcaml

(* Ranges of signals and the block that made them. The innermost one that has a signal names it. *)
let ranges : (int * int * string) list ref = ref []
let here () = Signal.Type.Uid.to_int (Signal.uid (Signal.wire 1))

let block name f =
  let low = here () in
  let value = f () in
  ranges := (low, here (), name) :: !ranges;
  value
;;

let exact : (int, string) Hashtbl.t = Hashtbl.create (module Int)
let one name s = Hashtbl.set exact ~key:(Signal.Type.Uid.to_int (Signal.uid s)) ~data:name

let name_of s =
  let uid = Signal.Type.Uid.to_int (Signal.uid s) in
  match Hashtbl.find exact uid with
  | Some name -> Some name
  | None ->
    List.filter !ranges ~f:(fun (low, high, _) -> low <= uid && uid < high)
    |> List.min_elt ~compare:(fun (a, b, _) (c, d, _) -> Int.compare (b - a) (d - c))
    |> Option.map ~f:(fun (_, _, name) -> name)
;;

let apply outputs =
  Signal_graph.iter (Signal_graph.create outputs) ~f:(fun s ->
    if Signal.Type.is_reg s && List.is_empty (Signal.names s)
    then Option.iter (name_of s) ~f:(fun name -> ignore (Signal.( -- ) s ("n_" ^ name) : Signal.t)))
;;
'''
# file: [(old, new)]. Each old text is there exactly once.
CHANGES = {
    'src/chip.ml': [
        ('  let clear = ~:(Top.synchronize ~clock i.rst_n) in',
         '  let clear = ~:(Marks.block "host__Reset" @@ fun () -> Top.synchronize ~clock i.rst_n) in'),
        ('  let uo_out = (gnd @: reg spec regs.irq @: xbar.uo)',
         '  let uo_out = (gnd @: (Marks.block "host__Interrupt_pin" @@ fun () -> reg spec regs.irq) @: xbar.uo)'),
        ('    Host_spi.create\n', '    Marks.block "host__Serial_port_of_the_host" @@ fun () -> Host_spi.create\n'),
        ('  let regs = Host_regs.create', '  let regs = Marks.block "host__Register_map" @@ fun () -> Host_regs.create'),
        ('    Crossbar.create\n', '    Marks.block "crossbar__Pin_crossbar" @@ fun () -> Crossbar.create\n'),
        ('    Engine_core.create_full\n', '    Marks.block "pipeline__Pipeline_of_the_engines" @@ fun () -> Engine_core.create_full\n'),
    ],
    'src/lanes.ml': [
        ('    Lane.create\n', '    Marks.block (Printf.sprintf "lane%d__Lane" k) @@ fun () -> Lane.create\n'),
    ],
    'src/engine_block.ml': [
        ('let cfg_ring spec (i : _ I.t) ~slot : Signal.t Cfg.t list =\n',
         'let cfg_ring spec (i : _ I.t) ~slot : Signal.t Cfg.t list =\n  Marks.block "ring0__Settings" @@ fun () ->\n'),
        ('  List.iteri ring ~f:(fun p this ->\n',
         '  List.iteri ring ~f:(fun p this ->\n    Marks.block (Printf.sprintf "ring%d__Settings" p) @@ fun () ->\n'),
        ('    reg_fb spec ~width:1 ~f:(fun p -> p &: ~:(slot_is e) |: bit cmd e)\n',
         '    Marks.block (Printf.sprintf "engine%d__Command" e) @@ fun () ->\n'
         '    reg_fb spec ~width:1 ~f:(fun p -> p &: ~:(slot_is e) |: bit cmd e)\n'),
        ('  let ctx_stages = [ q0; q1; q2; q3 ] in\n',
         '  let ctx_stages = [ q0; q1; q2; q3 ] in\n'
         '  List.iteri ctx_stages ~f:(fun p c ->\n'
         '    Ctx.iter2 Ctx.port_names c ~f:(fun field s -> Marks.one (Printf.sprintf "ring%d__%s" p field) s));\n'),
        ('  let held v = List.map engines ~f:(fun e -> reg spec',
         '  let held v = List.map engines ~f:(fun e ->\n'
         '    Marks.block (Printf.sprintf "engine%d__Pin_values" e) @@ fun () -> reg spec'),
        ('  let txf =\n    List.map engines ~f:(fun e ->\n',
         '  let txf =\n    List.map engines ~f:(fun e ->\n'
         '      Marks.block (Printf.sprintf "engine%d__Send_queue" e) @@ fun () ->\n'),
        ('  let rxf =\n    List.map engines ~f:(fun e ->\n',
         '  let rxf =\n    List.map engines ~f:(fun e ->\n'
         '      Marks.block (Printf.sprintf "engine%d__Receive_queue" e) @@ fun () ->\n'),
        ('  let sticky set e =\n',
         '  let sticky set e =\n    Marks.block (Printf.sprintf "engine%d__Interrupt" e) @@ fun () ->\n'),
        ('    List.map engines ~f:(fun e ->\n      (* Start clears',
         '    List.map engines ~f:(fun e ->\n'
         '      Marks.block (Printf.sprintf "engine%d__Interrupt" e) @@ fun () ->\n      (* Start clears'),
        ('  let slot = reg_fb', '  let slot = Marks.block "pipeline__Turn" @@ fun () -> reg_fb'),
        ('  let cycles = reg_fb', '  let cycles = Marks.block "pipeline__Clock_counter" @@ fun () -> reg_fb'),
        ('  <== reg_fb spec ~width:8 ~f:(fun f ->\n    f &:',
         '  <== (Marks.block "pipeline__Event_flags" @@ fun () -> reg_fb spec ~width:8 ~f:(fun f ->\n    f &:'),
        ('|: s.flag_set |: i.host_flag_set);', '|: s.flag_set |: i.host_flag_set));'),
    ],
    'bin/generate.ml': [
        ('  | [ "engine_block" ] ->\n',
         '  | [ "named" ] ->\n'
         '    let module C = Circuit.With_interface (Chip.I) (Chip.O) in\n'
         '    let circuit = C.create_exn ~name:Chip.module_name (fun i ->\n'
         '      let o = Chip.create ~memory:Macro i in\n'
         '      Marks.apply (Chip.O.to_list o);\n'
         '      o) in\n'
         '    print_string header;\n    Rtl.print Verilog circuit\n'
         '  | [ "engine_block" ] ->\n'),
    ],
}


def printed(work):
    env = {k: v for k, v in os.environ.items() if k != 'DUNE_BUILD_DIR'}
    subprocess.run(['dune', 'build', '--root', '.', './bin/generate.exe'], cwd=work, env=env, check=True)
    exe = work / '_build/default/bin/generate.exe'
    return [subprocess.run([exe, *more], capture_output=True, text=True, check=True).stdout for more in ([], ['named'])]


def registers():
    with tempfile.TemporaryDirectory(prefix='chameleon-names.') as folder:
        work = Path(folder) / 'hw'
        shutil.copytree(ROOT / 'hw', work, ignore=shutil.ignore_patterns('_build', 'test'))
        (work / 'src/marks.ml').write_text(MARKS)
        for name, changes in CHANGES.items():
            text = (work / name).read_text()
            for old, new in changes:
                if text.count(old) != 1:
                    raise SystemExit(f'names.py: {name} has {text.count(old)} times {old!r}')
                text = text.replace(old, new)
            (work / name).write_text(text)
        plain, named = printed(work)
    if plain != (ROOT / 'src/chameleon.v').read_text():
        raise SystemExit('names.py: the marked copy does not print src/chameleon.v')
    left, right = plain.splitlines(), named.splitlines()
    if len(left) != len(right):
        raise SystemExit('names.py: the names change more than names')
    out = {}
    for a, b in zip(left, right):
        reg, new = re.match(r'\s*reg (?:\[(\d+):0\] )?(\w+);', a), re.match(r'\s*reg (?:\[(\d+):0\] )?(\w+);', b)
        if bool(reg) != bool(new) or reg and reg[1] != new[1]:
            raise SystemExit(f'names.py: these lines should be the same register:\n{a}\n{b}')
        if reg:
            out[reg[2]] = [int(reg[1] or 0) + 1, re.sub(r'_\d+$', '', new[2][2:]) if new[2].startswith('n_') else '']
    return out


if __name__ == '__main__':
    regs = registers()
    Path(sys.argv[1]).write_text(json.dumps(regs, indent=0, sort_keys=True) + '\n')
    print(len(regs), 'registers,', sum(w for w, _ in regs.values()), 'bits,', sum(not n for _, n in regs.values()), 'without a name')
