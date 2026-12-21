(* Lane TX path: queue, line states, codecs, stuffer and CRC emit, checked
   against published vectors. Line samples are one per LDIV period; see
   Lane_sim.render for the characters. *)

open! Core
open Lane_sim

let period = 4

(* Start a lane with [mode]; returns the clock of the first bit boundary. *)
let start ?(setup = fun _ -> ()) m =
  let t = create () in
  ldiv t period;
  setup t;
  let c0 = t.clock in
  mode t m;
  t, c0 + 1
;;

let line_string ?diff ?(count = 40) ?(per = period) (t, from) =
  render ?diff (samples t ~from ~period:per ~count)
;;

(* Strip the idle samples before and after the driven part. *)
let driven s = String.strip s ~drop:(Char.equal '.')

let%expect_test "USB SYNC in NRZI is KJKJKJKK" =
  (* USB 2.0 specification, section 7.1.10: SYNC is the data 00000001 sent
     NRZI, which the line shows as KJKJKJKK. *)
  let ((t, _) as s) = start (m_tx lor m_codec L.codec_nrzi lor m_diff) in
  push t 8 0x80;
  cycles t (12 * period);
  print_endline (line_string ~diff:true ~count:14 s);
  [%expect {| .KJKJKJKK.... |}]
;;

let%expect_test "USB bit stuffing: a 0 after six ones" =
  (* USB 2.0 section 7.1.9 and figure 7-33: after six consecutive ones the
     transmitter inserts a zero. Shown before NRZI (codec NRZ). *)
  let ((t, _) as s) =
    start ~setup:(fun t -> ctrl t ~stuff_n:6 ~kind:0 ()) (m_tx lor m_stuff)
  in
  push t 8 0xFF;
  push t 2 0b10;
  cycles t (16 * period);
  print_endline (driven (line_string s));
  [%expect {| 11111101101 |}]
;;

let%expect_test "USB bit stuffing with NRZI on the line" =
  (* The same data in NRZI: the stuffed 0 forces a transition after six
     bit times without one (USB 2.0 figure 7-34). *)
  let ((t, _) as s) =
    start
      ~setup:(fun t -> ctrl t ~stuff_n:6 ~kind:0 ())
      (m_tx lor m_stuff lor m_codec L.codec_nrzi lor m_diff)
  in
  push t 8 0xFF;
  cycles t (14 * period);
  print_endline (driven (line_string ~diff:true s));
  [%expect {| JJJJJJKKK |}]
;;

let%expect_test "CAN bit stuffing: stuff bits count in the next run" =
  (* ISO 11898-1, bit stuffing: after five identical bits the transmitter
     inserts one complementary bit, and that bit counts towards the next
     run. Data 0000011110 becomes 00000[1]1111[0]0. *)
  let ((t, _) as s) =
    start ~setup:(fun t -> ctrl t ~stuff_n:5 ~kind:2 ()) (m_tx lor m_stuff)
  in
  push_bits t [ 0; 0; 0; 0; 0; 1; 1; 1; 1; 0 ];
  cycles t (16 * period);
  print_endline (driven (line_string s));
  [%expect {| 000001111100 |}]
;;

let%expect_test "a stuff bit due after the last bit is still sent" =
  let ((t, _) as s) =
    start ~setup:(fun t -> ctrl t ~stuff_n:5 ~kind:2 ()) (m_tx lor m_stuff)
  in
  push_bits t [ 1; 0; 0; 0; 0; 0 ];
  cycles t (12 * period);
  print_endline (driven (line_string s));
  [%expect {| 1000001 |}]
;;

let%expect_test "Manchester, both conventions" =
  (* Codec 2 (IEEE 802.3): 0 is high then low. Codec 3 (G. E. Thomas): 0
     is low then high. Data 0110, LDIV is the half-bit period. *)
  List.iter [ L.codec_man_ieee; L.codec_man_thomas ] ~f:(fun codec ->
    let ((t, _) as s) = start (m_tx lor m_codec codec) in
    push_bits t [ 0; 1; 1; 0 ];
    cycles t (14 * period);
    print_endline (driven (line_string s)));
  [%expect {|
    10010110
    01101001
    |}]
;;

let%expect_test "tx_inv and differential: idle is not driven" =
  let ((t, _) as s) = start (m_tx lor m_diff lor m_tx_inv) in
  push_bits t [ 1; 0; 0 ];
  cycles t (8 * period);
  print_endline (line_string ~diff:true ~count:8 s);
  [%expect {| .KJJ.... |}]
;;

let%expect_test "USB end of packet: SE0, SE0, J in queue order" =
  (* USB 2.0 section 7.1.13.2: EOP is two bit times of SE0 then one bit
     time of J. The line commands follow the queued bits with no gap. *)
  let ((t, _) as s) = start (m_tx lor m_codec L.codec_nrzi lor m_diff) in
  push t 8 0x80;
  line t L.line_se0;
  push t 2 0;
  line t L.line_idle;
  push t 1 0;
  line t L.line_normal;
  cycles t (16 * period);
  print_endline (line_string ~diff:true ~count:16 s);
  [%expect {| .KJKJKJKK00J.... |}]
;;

let%expect_test "line state with an empty queue applies at the next boundary" =
  let ((t, _) as s) = start (m_tx lor m_diff) in
  cycles t (2 * period);
  line t L.line_se0;
  cycles t (3 * period);
  line t L.line_active;
  cycles t (2 * period);
  line t L.line_normal;
  cycles t (3 * period);
  print_endline (line_string ~diff:true ~count:12 s);
  [%expect {| ...000KK... |}]
;;

(* Catalogue check values: Greg Cook, "Catalogue of parametrised CRC
   algorithms" (reveng.sourceforge.io/crc-catalogue), CRC of the ASCII
   string "123456789". *)
let catalogue =
  [ "CRC-5/USB", 5, 0x05, 0x1F, 0x1F, true, 0x19
  ; "CRC-8/MAXIM-DOW", 8, 0x31, 0x00, 0x00, true, 0xA1
  ; "CRC-15/CAN", 15, 0x4599, 0x0000, 0x0000, false, 0x059E
  ; "CRC-16/USB", 16, 0x8005, 0xFFFF, 0xFFFF, true, 0xB4C8
  ; "CRC-16/IBM-SDLC", 16, 0x1021, 0xFFFF, 0xFFFF, true, 0x906E
  ; "CRC-32/ISO-HDLC", 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, true, 0xCBF43926
  ]
;;

let message = List.map (String.to_list "123456789") ~f:Char.to_int

(* Send [bits] with the TX CRC on, emit the CRC, and return the emitted
   bits in line order. *)
let send_with_crc ~w ~poly ~init ~xorout ~refout bits =
  let t, from =
    start
      ~setup:(fun t ->
        ignore (crc_cfg t ~w ~poly ~init ~xorout ~residue:0 ~refout : int * bool);
        ctrl t ~crc_w:w ())
      (m_tx lor m_crc_tx)
  in
  crc_reset t 1;
  push_bits t bits;
  emit t;
  wait_status t L.st_tx_idle 1;
  cycles t period;
  let line =
    samples t ~from ~period ~count:((t.clock - from) / period)
    |> List.map ~f:(fun (p, _, _) -> p)
    |> List.drop_while ~f:(fun p -> p = 1)
  in
  (* The data starts with a 0 bit in every test below, so leading idle
     ones are dropped and the CRC follows the data. *)
  List.sub line ~pos:(List.length bits) ~len:w
;;

let%expect_test "CRC check values from the catalogue, through crc emit" =
  List.iter catalogue ~f:(fun (name, w, poly, init, xorout, refl, check) ->
    (* Reflected algorithms take each byte least significant bit first;
       the others most significant bit first. *)
    let bits =
      if refl
      then lsb_bits message
      else List.concat_map message ~f:(fun b -> msb_bits 8 b)
    in
    (* "1" is 0x31: LSB first it starts with a 1, which the idle ones would
       hide. So a 0 marker bit goes first, and the CRC reset is queued after
       it, so the CRC does not see it. *)
    let emitted =
      let t, from =
        start
          ~setup:(fun t ->
            ignore (crc_cfg t ~w ~poly ~init ~xorout ~residue:0 ~refout:refl : int * bool);
            ctrl t ~crc_w:w ())
          (m_tx lor m_crc_tx)
      in
      push t 1 0;
      crc_reset t 1;
      push_bits t bits;
      emit t;
      wait_status t L.st_tx_idle 1;
      cycles t period;
      let line =
        samples t ~from ~period ~count:((t.clock - from) / period)
        |> List.map ~f:(fun (p, _, _) -> p)
        |> List.drop_while ~f:(fun p -> p = 1)
      in
      List.sub line ~pos:(1 + List.length bits) ~len:w
    in
    let value =
      List.foldi emitted ~init:0 ~f:(fun k acc b ->
        if refl then acc lor (b lsl k) else acc lor (b lsl (w - 1 - k)))
    in
    printf "%-16s 0x%0*X %s\n" name ((w + 3) / 4) value (if value = check then "ok" else "WRONG"));
  [%expect {|
    CRC-5/USB        0x19 ok
    CRC-8/MAXIM-DOW  0xA1 ok
    CRC-15/CAN       0x059E ok
    CRC-16/USB       0xB4C8 ok
    CRC-16/IBM-SDLC  0x906E ok
    CRC-32/ISO-HDLC  0xCBF43926 ok
    |}]
;;

let%expect_test "USB token CRC5 and SETUP data CRC16 on the line" =
  (* A SETUP token to address 0, endpoint 0 is the bytes 2D 00 10 in USB
     traces: 11 zero bits, then CRC5 field 00010 sent LSB first (01000).
     The GET_DESCRIPTOR(device, 64) SETUP data 80 06 00 01 00 00 40 00 is
     followed by CRC16 bytes DD 94 (USB 2.0 section 8.3.5; values as seen in
     any USB trace of enumeration). *)
  let token = send_with_crc ~w:5 ~poly:0x05 ~init:0x1F ~xorout:0x1F ~refout:true (List.init 11 ~f:(fun _ -> 0)) in
  print_endline (bits_to_string token);
  let data = lsb_bits [ 0x80; 0x06; 0x00; 0x01; 0x00; 0x00; 0x40; 0x00 ] in
  let crc16 = send_with_crc ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF ~refout:true data in
  let byte k = List.foldi (List.sub crc16 ~pos:(8 * k) ~len:8) ~init:0 ~f:(fun i a b -> a lor (b lsl i)) in
  printf "%02X %02X\n" (byte 0) (byte 1);
  [%expect {|
    01000
    DD 94
    |}]
;;

(* Bit-serial reference for the left-aligned CRC (architecture.md 4.5):
   the emitted bits, in line order. *)
let ref_crc ~w ~poly ~init ~xorout bits =
  let mask = (1 lsl w) - 1 in
  let r =
    List.fold bits ~init ~f:(fun r b ->
      let fb = ((r lsr (w - 1)) land 1) lxor b in
      ((r lsl 1) land mask) lxor if fb = 1 then poly else 0)
  in
  msb_bits w (r lxor xorout)
;;

let%expect_test "CRC markers act in queue order" =
  (* Packet A, crc emit, crc reset, packet B, crc emit, all queued before
     A is sent: the second CRC covers B only. *)
  let w, poly, init, xorout = 16, 0x8005, 0xFFFF, 0xFFFF in
  let t, from =
    start
      ~setup:(fun t ->
        ignore (crc_cfg t ~w ~poly ~init ~xorout ~residue:0 ~refout:true : int * bool);
        ctrl t ~crc_w:w ())
      (m_tx lor m_crc_tx)
  in
  let a = [ 0; 1; 1; 0; 1; 0; 0; 1 ] in
  let b = [ 0; 0; 1; 1; 1; 0; 1; 0 ] in
  crc_reset t 1;
  push_bits t a;
  emit t;
  printf "emit ready while A's CRC is pending: %d\n" (geti t.o.status.crc_emit_ready);
  crc_reset t 1;
  push_bits t b;
  wait_status t L.st_tx_idle 0;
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
  let expect = a @ ref_crc ~w ~poly ~init ~xorout a @ b @ ref_crc ~w ~poly ~init ~xorout b in
  printf
    "line %s\nsent %d bits, %s\n"
    (bits_to_string line)
    (List.length expect)
    (if List.equal Int.equal (List.take line (List.length expect)) expect then "matches reference" else "WRONG");
  [%expect {|
    emit ready while A's CRC is pending: 0
    line 0110100100000011100010110011101000000010011000011
    sent 48 bits, matches reference
    |}]
;;

let%expect_test "crc emit leaves the CRC: a second emit sends it again (B-02)" =
  (* architecture.md 4.5: after an emit the TX CRC is not fed until the next
     TX reset, so a second emit with no reset in between sends the same
     value. A reset issued before the second emit, with no bit queued after
     it yet, waits for the next queued bit and does not touch that emit. *)
  let w, poly, init, xorout = 16, 0x8005, 0xFFFF, 0xFFFF in
  let t, from =
    start
      ~setup:(fun t ->
        ignore (crc_cfg t ~w ~poly ~init ~xorout ~residue:0 ~refout:true : int * bool);
        ctrl t ~crc_w:w ())
      (m_tx lor m_crc_tx)
  in
  let a = [ 0; 1; 1; 0; 1; 0; 0; 1 ] in
  let c = [ 1; 0; 1; 1; 0; 0; 1; 0 ] in
  let emit_when_ready () =
    while geti t.o.status.crc_emit_ready = 0 do
      cycle t
    done;
    emit t
  in
  crc_reset t 1;
  push_bits t a;
  emit t;
  crc_reset t 1;
  emit_when_ready ();
  push_bits t c;
  emit_when_ready ();
  wait_status t L.st_tx_idle 1;
  cycles t period;
  let line =
    samples t ~from ~period ~count:((t.clock - from) / period)
    |> List.map ~f:(fun (p, _, _) -> p)
    |> List.drop_while ~f:(fun p -> p = 1)
  in
  let crc_a = ref_crc ~w ~poly ~init ~xorout a in
  let expect = a @ crc_a @ crc_a @ c @ ref_crc ~w ~poly ~init ~xorout c in
  printf
    "second CRC %s\nfirst CRC  %s\n%s\n"
    (bits_to_string (List.sub line ~pos:(8 + w) ~len:w))
    (bits_to_string crc_a)
    (if List.equal Int.equal (List.take line (List.length expect)) expect
     then "matches reference"
     else "WRONG");
  [%expect {|
    second CRC 0000001110001011
    first CRC  0000001110001011
    matches reference
    |}]
;;

let%expect_test "TX status: room, ready, idle" =
  let t, _ = start m_tx in
  let show label =
    printf
      "%-22s room %2d ready %d idle %d\n"
      label
      (tx_room t)
      (st t L.st_tx_ready)
      (st t L.st_tx_idle)
  in
  show "empty";
  push t 20 0;
  show "20 queued";
  push t 5 0;
  show "25 queued";
  push t 7 0;
  show "32 queued";
  cycles t (31 * period);
  show "one bit queued";
  cycles t period;
  show "last bit on the line";
  cycles t period;
  show "after the last bit";
  [%expect {|
    empty                  room 32 ready 1 idle 1
    20 queued              room 12 ready 1 idle 0
    25 queued              room  7 ready 0 idle 0
    32 queued              room  0 ready 0 idle 0
    one bit queued         room 31 ready 1 idle 0
    last bit on the line   room 32 ready 1 idle 0
    after the last bit     room 32 ready 1 idle 1
    |}]
;;

let%expect_test "CAN frame: stuffing runs on through the emitted CRC15" =
  (* A base-format data frame, ID 0x000, DLC 1, data 0x00: SOF, 11-bit ID,
     RTR, IDE, r0, DLC, data, then CRC15 (ISO 11898-1). Mostly zeros, so it
     is dense with stuff bits, including inside the CRC. The reference is the
     ISO rule applied in software to the frame and the reference CRC. *)
  let frame = [ 0 ] @ msb_bits 11 0 @ [ 0; 0; 0 ] @ msb_bits 4 1 @ msb_bits 8 0 in
  let crc = ref_crc ~w:15 ~poly:0x4599 ~init:0 ~xorout:0 frame in
  let ref_stuffed =
    let out = Queue.create () in
    let last = ref (-1) in
    let cnt = ref 0 in
    List.iter (frame @ crc) ~f:(fun b ->
      Queue.enqueue out b;
      if b = !last then incr cnt else (last := b; cnt := 1);
      if !cnt = 5
      then (
        Queue.enqueue out (1 - b);
        last := 1 - b;
        cnt := 1));
    Queue.to_list out
  in
  let t, from =
    start
      ~setup:(fun t ->
        ignore (crc_cfg t ~w:15 ~poly:0x4599 ~init:0 ~xorout:0 ~residue:0 ~refout:false : int * bool);
        ctrl t ~crc_w:15 ~stuff_n:5 ~kind:2 ())
      (m_tx lor m_crc_tx lor m_stuff)
  in
  crc_reset t 1;
  push_bits t frame;
  emit t;
  wait_status t L.st_tx_idle 1;
  cycles t period;
  let line =
    samples t ~from ~period ~count:((t.clock - from) / period)
    |> List.filter_map ~f:(fun (p, _, oe) -> if oe = 1 then Some p else None)
  in
  printf
    "frame+CRC %d bits, on the line %d bits\nline %s\n%s\n"
    (List.length frame + 15)
    (List.length line)
    (bits_to_string line)
    (if List.equal Int.equal line ref_stuffed then "matches the reference" else "WRONG");
  [%expect {|
    frame+CRC 42 bits, on the line 46 bits
    line 0000010000010000010001000001000100010000100110
    matches the reference
    |}]
;;
