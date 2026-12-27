(* The definition in software against numbers from outside this project. *)

open! Core
open Judge

let bytes s = String.to_list s |> List.map ~f:Char.to_int
let msb_first s = List.concat_map (bytes s) ~f:(fun b -> Definition.bits_of ~width:8 b Msb)
let lsb_first s = List.concat_map (bytes s) ~f:(fun b -> Definition.bits_of ~width:8 b Lsb)

(* The check values of the CRC catalogue (reveng) for "123456789" *)
let%expect_test "standard CRCs" =
  let show name ?(xorout = 0) ~width ~poly ~init bits =
    printf "%-22s %X\n" name (Definition.crc ~width ~poly ~init bits lxor xorout)
  in
  let m = msb_first "123456789" in
  show "CRC-8/SMBUS" ~width:8 ~poly:0x07 ~init:0 m;
  show "CRC-16/IBM-3740" ~width:16 ~poly:0x1021 ~init:0xffff m;
  show "CRC-16/XMODEM" ~width:16 ~poly:0x1021 ~init:0 m;
  show "CRC-24/OPENPGP" ~width:24 ~poly:0x864cfb ~init:0xb704ce m;
  show "CRC-32/BZIP2" ~width:32 ~poly:0x04c11db7 ~init:0xffffffff ~xorout:0xffffffff m;
  show "CRC-32/MPEG-2" ~width:32 ~poly:0x04c11db7 ~init:0xffffffff m;
  (* With the lowest bit first the register holds the published value reversed *)
  let reversed =
    Definition.crc ~width:32 ~poly:0x04c11db7 ~init:0xffffffff (lsb_first "123456789")
    lxor 0xffffffff
  in
  printf
    "%-22s %X\n"
    "CRC-32/ISO-HDLC"
    (List.foldi (Definition.bits_of ~width:32 reversed Msb) ~init:0 ~f:(fun i v b -> v lor (b lsl i)));
  [%expect
    {|
    CRC-8/SMBUS            F4
    CRC-16/IBM-3740        29B1
    CRC-16/XMODEM          31C3
    CRC-24/OPENPGP         21CF02
    CRC-32/BZIP2           FC891918
    CRC-32/MPEG-2          376E6E7
    CRC-32/ISO-HDLC        CBF43926
    |}]
;;

let%expect_test "a UART character and a USB byte by hand" =
  (* 0x41 = 1000 0010 lowest bit first, two ones: 0 10000010 0 1. 0x07: 0 11100000 1 1 *)
  print_endline (Definition.chips Example.uart ~users:[] ~payload:[ 0x41; 0x07 ]);
  (* 0xff 0x01. The last bit of the head is a one, so five more ones fill the count: five
     ones, the stuffed 0, three ones, then 1 and seven zeros. A 0 is an edge *)
  print_endline (Definition.chips Example.usb ~users:[] ~payload:[ 0xff; 0x01 ]);
  [%expect
    {|
    010101010110100000100101110000011
    0101010000000111110101010
    |}]
;;

let%expect_test "a Manchester frame by hand" =
  (* length 2, payload 9 and 6: 0010 1001 0110, then the CRC-4 with x^4 + x + 1:
     0x2960 divided by 0x13 leaves 0xc, 1100 *)
  print_endline (Definition.chips Example.small ~users:[] ~payload:[ 9; 6 ]);
  [%expect {| 1110001101011001100101100110100110100101 |}]
;;
