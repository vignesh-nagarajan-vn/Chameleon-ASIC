(* CRC preset B (ISA v1.4, isa.md 4.5, architecture.md 3.1 and 4.5). The
   CRC values are the ones the single-preset tests already check: a USB SETUP
   token's CRC5 field 01000 and the GET_DESCRIPTOR data's CRC16 bytes DD 94,
   and the catalogue check values of "123456789". *)

open! Core
open Lane_sim

let la w v = (v lsl (32 - w)) land 0xFFFF_FFFF

(* Preset B in lane config registers 8 to 12. *)
let preset_b t ~w ~poly ~init ~xorout ~residue ~refout =
  cfg t L.addr_crc_poly_b (la w poly);
  cfg t L.addr_crc_init_b (la w init);
  cfg t L.addr_crc_xorout_b (la w xorout);
  cfg t L.addr_crc_residue_b (la w residue);
  (* bits above 5 are ignored: a stuff setting here must change nothing *)
  cfg t L.addr_crc_ctrl_b ((w land 31) lor (refout lsl 5) lor (1 lsl 8))
;;

let reset_tx = 1
let reset_rx = 2
let preset_b_bit = 4

let%expect_test "TX: CRC5 then CRC16 on one lane; the select travels with its reset" =
  let period = 4 in
  let t = create () in
  ldiv t period;
  (* A: CRC-5/USB. B: CRC-16/USB. *)
  ignore (crc_cfg t ~w:5 ~poly:0x05 ~init:0x1F ~xorout:0x1F ~residue:0 ~refout:true : int * bool);
  ctrl t ~crc_w:5 ~refout:1 ();
  preset_b t ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF ~residue:0 ~refout:1;
  let from = t.clock + 1 in
  mode t (m_tx lor m_crc_tx);
  let token = List.init 11 ~f:(fun _ -> 0) in
  let data = lsb_bits [ 0x80; 0x06; 0x00; 0x01; 0x00; 0x00; 0x40; 0x00 ] in
  push t 1 0;
  (* Two resets before the same bit: the last one's preset, A, applies. *)
  crc_reset t (reset_tx lor preset_b_bit);
  crc_reset t reset_tx;
  push_bits t token;
  emit t;
  (* Issued while the token and its CRC are still queued. B must reach the
     data packet only, so the token's CRC stays CRC5. *)
  crc_reset t reset_tx;
  crc_reset t (reset_tx lor preset_b_bit);
  push_bits t data;
  while geti t.o.status.crc_emit_ready = 0 do
    cycle t
  done;
  emit t;
  wait_status t L.st_tx_idle 1;
  cycles t period;
  let line =
    samples t ~from ~period ~count:((t.clock - from) / period)
    |> List.map ~f:(fun (p, _, _) -> p)
    |> List.drop_while ~f:(fun p -> p = 1)
  in
  let crc5 = List.sub line ~pos:12 ~len:5 in
  let crc16 = List.sub line ~pos:(17 + 64) ~len:16 in
  let byte k = List.foldi (List.sub crc16 ~pos:(8 * k) ~len:8) ~init:0 ~f:(fun i a b -> a lor (b lsl i)) in
  printf "token %s, CRC5 %s\n" (bits_to_string (List.sub line ~pos:1 ~len:11)) (bits_to_string crc5);
  printf "data ok %b, CRC16 %02X %02X\n" (List.equal Int.equal (List.sub line ~pos:17 ~len:64) data) (byte 0) (byte 1);
  [%expect {|
    token 00000000000, CRC5 01000
    data ok true, CRC16 DD 94
    |}]
;;

let usb_sync = [ 0; 0; 0; 0; 0; 0; 0; 1 ]
let usb_sync_cfg = (0xFF lsl 16) lor 0x01

let%expect_test "RX: the select acts at once and sets IN crc and CRC_OK" =
  let t = create () in
  ldiv t 8;
  (* A: CRC-15/CAN, not reflected. B: CRC-16/USB with its residue. *)
  ignore (crc_cfg t ~w:15 ~poly:0x4599 ~init:0 ~xorout:0 ~residue:0 ~refout:false : int * bool);
  ctrl t ~crc_w:15 ~refout:0 ();
  preset_b t ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF ~residue:0x800D ~refout:1;
  cfg t L.addr_sync usb_sync_cfg;
  mode t (m_tx lor m_rx lor m_loop lor m_sync lor m_crc_rx);
  crc_reset t (reset_rx lor preset_b_bit);
  arm t;
  push_bits t usb_sync;
  let msg = List.map (String.to_list "123456789") ~f:Char.to_int in
  let receive bits = ignore (send_receive t bits ~receive:(List.length bits) : int list) in
  let show what = printf "%-26s IN crc 0x%X, CRC_OK %d\n" what (crc_read t) (st t L.st_crc_ok) in
  receive (lsb_bits msg);
  show "B, message";
  (* The message followed by its CRC leaves the USB residue 0x800D:
     0x800D xor 0xFFFF = 0x7FF2, reflected 0x4FFE. *)
  receive (lsb_bits [ 0xC8; 0xB4 ]);
  show "B, message and CRC";
  (* In loop mode the idle line delivers 1 bits, which would be fed to the
     CRC. Re-arming stops that until the next SYNC, and keeps the CRC. *)
  arm t;
  (* Bit 2 without a direction changes no select. *)
  crc_reset t preset_b_bit;
  show "preset bit alone";
  crc_reset t reset_rx;
  push_bits t usb_sync;
  receive (List.concat_map msg ~f:(msb_bits 8));
  show "A, message";
  [%expect {|
    B, message                 IN crc 0xB4C8, CRC_OK 0
    B, message and CRC         IN crc 0x4FFE, CRC_OK 1
    preset bit alone           IN crc 0x4FFE, CRC_OK 1
    A, message                 IN crc 0x59E, CRC_OK 0
    |}]
;;
