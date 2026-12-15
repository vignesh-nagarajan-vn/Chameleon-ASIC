(* Lane RX path: loop round trips through each codec, sync, destuffing, CRC
   check and read, buffer limits, and the DPLL against a line whose bit rate
   is off by 2% and jittered. *)

open! Core
open Lane_sim

let usb_crc16 t = crc_cfg t ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF ~residue:0x800D ~refout:true
let can_crc15 t = crc_cfg t ~w:15 ~poly:0x4599 ~init:0 ~xorout:0 ~residue:0 ~refout:false

(* USB SYNC, 00000001 in line order. As a pattern, bit 0 is the newest bit. *)
let usb_sync = [ 0; 0; 0; 0; 0; 0; 0; 1 ]
let usb_sync_cfg = (0xFF lsl 16) lor 0x01

let random_bits ~seed n =
  let st = Random.State.make [| seed |] in
  List.init n ~f:(fun _ -> Random.State.int st 2)
;;

(* Long runs of ones and zeros, so the stuffer and destuffer work. *)
let test_data = List.init 16 ~f:(fun _ -> 1) @ List.init 9 ~f:(fun _ -> 0) @ random_bits ~seed:1 39

(* Start of frame after idle ones (CAN style): pattern 10, newest bit 0. *)
let sof_cfg = (0b11 lsl 16) lor 0b10

let round_trip ?(preamble = [ 0; 1; 0; 1; 0; 1; 0; 1 ] @ usb_sync) ?(sync_cfg = usb_sync_cfg) ~name ~codec ~stuff_n ~kind ~crc ~ldiv:l () =
  let t = create () in
  ldiv t l;
  let w, _ = crc t in
  ctrl t ~crc_w:w ~refout:1 ~stuff_n ~kind ~idle_bits:4 ();
  cfg t L.addr_sync sync_cfg;
  let stuff = if stuff_n > 0 then m_stuff else 0 in
  mode
    t
    (m_tx lor m_rx lor m_loop lor m_diff lor m_sync lor m_crc_tx lor m_crc_rx lor stuff lor m_codec codec);
  crc_reset t 3;
  arm t;
  (* The default preamble of alternating bits lets the Manchester decoder
     align before the USB SYNC. *)
  push_bits t preamble;
  crc_reset t 1;
  let n = List.length test_data in
  let got = send_receive t test_data ~receive:(n + w) ~after_push:(fun () -> emit t) in
  let got = List.take got n in
  printf
    "%-26s data %s, SYNC %d, STUFF_ERR %d, CRC_OK %d\n"
    name
    (if List.equal Int.equal got test_data then "ok" else "WRONG " ^ bits_to_string got)
    (st t L.st_sync)
    (st t L.st_stuff_err)
    (st t L.st_crc_ok)
;;

let%expect_test "loop round trips through each codec" =
  round_trip ~name:"NRZ" ~codec:L.codec_nrz ~stuff_n:0 ~kind:0 ~crc:usb_crc16 ~ldiv:4 ();
  round_trip ~name:"NRZI, stuff 6 ones (USB)" ~codec:L.codec_nrzi ~stuff_n:6 ~kind:0 ~crc:usb_crc16 ~ldiv:4 ();
  (* SYNC 00000001 would be stuffed by these two, so they use a CAN start
     of frame after the idle ones. *)
  round_trip ~preamble:[ 0 ] ~sync_cfg:sof_cfg ~name:"NRZ, stuff 5 same (CAN)" ~codec:L.codec_nrz ~stuff_n:5 ~kind:2 ~crc:can_crc15 ~ldiv:5 ();
  round_trip ~preamble:[ 0 ] ~sync_cfg:sof_cfg ~name:"NRZ, stuff 5 zeros" ~codec:L.codec_nrz ~stuff_n:5 ~kind:1 ~crc:usb_crc16 ~ldiv:3 ();
  round_trip ~name:"Manchester IEEE" ~codec:L.codec_man_ieee ~stuff_n:0 ~kind:0 ~crc:usb_crc16 ~ldiv:4 ();
  round_trip ~name:"Manchester Thomas" ~codec:L.codec_man_thomas ~stuff_n:0 ~kind:0 ~crc:can_crc15 ~ldiv:2 ();
  [%expect {|
    NRZ                        data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    NRZI, stuff 6 ones (USB)   data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    NRZ, stuff 5 same (CAN)    data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    NRZ, stuff 5 zeros         data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    Manchester IEEE            data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    Manchester Thomas          data ok, SYNC 1, STUFF_ERR 0, CRC_OK 1
    |}]
;;

(* The RX CRC read returns the catalogue value (Greg Cook, CRC catalogue,
   check of "123456789") after output reflection and the final XOR. *)
let%expect_test "IN crc reads the RX CRC after reflection and final XOR" =
  let check ~name ~crc ~refl ~expect =
    let t = create () in
    (* 8 clocks a bit: the CRC is read before the next idle bit arrives. *)
    ldiv t 8;
    let w, _ = crc t in
    ctrl t ~crc_w:w ~refout:(if refl then 1 else 0) ();
    cfg t L.addr_sync usb_sync_cfg;
    mode t (m_tx lor m_rx lor m_loop lor m_sync lor m_crc_rx);
    crc_reset t 2;
    arm t;
    push_bits t usb_sync;
    let msg = List.map (String.to_list "123456789") ~f:Char.to_int in
    let bits = if refl then lsb_bits msg else List.concat_map msg ~f:(msb_bits 8) in
    ignore (send_receive t bits ~receive:(List.length bits) : int list);
    printf "%-16s 0x%X %s\n" name (crc_read t) (if crc_read t = expect then "ok" else "WRONG")
  in
  check ~name:"CRC-16/USB" ~crc:usb_crc16 ~refl:true ~expect:0xB4C8;
  check ~name:"CRC-15/CAN" ~crc:can_crc15 ~refl:false ~expect:0x059E;
  check
    ~name:"CRC-32/ISO-HDLC"
    ~crc:(fun t ->
      crc_cfg t ~w:32 ~poly:0x04C11DB7 ~init:0xFFFFFFFF ~xorout:0xFFFFFFFF ~residue:0xC704DD7B ~refout:true)
    ~refl:true
    ~expect:0xCBF43926;
  [%expect {|
    CRC-16/USB       0xB4C8 ok
    CRC-15/CAN       0x59E ok
    CRC-32/ISO-HDLC  0xCBF43926 ok
    |}]
;;

let%expect_test "stuff violation, buffer full, SE0 and RX_IDLE" =
  let t = create () in
  ldiv t 4;
  ctrl t ~stuff_n:6 ~kind:0 ~idle_bits:3 ();
  cfg t L.addr_sync usb_sync_cfg;
  (* Bits are queued with stuffing off; then MODE turns stuffing on, which
     acts at once on the RX side only. *)
  mode t (m_tx lor m_rx lor m_loop lor m_sync);
  arm t;
  push_bits t usb_sync;
  push_bits t [ 1; 1; 1; 1; 1; 1; 1; 0 ];
  mode t (m_tx lor m_rx lor m_loop lor m_sync lor m_stuff);
  push_bits t (List.init 40 ~f:(fun k -> k land 1));
  wait_status t L.st_stuff_err 1;
  printf "STUFF_ERR %d after seven ones\n" (st t L.st_stuff_err);
  wait_status t L.st_tx_idle 1;
  cycles t 20;
  printf "buffer holds %d bits: %s\n" (rx_count t) (bits_to_string (List.init 32 ~f:(fun k -> (rx_data t lsr k) land 1)));
  printf "RX_IDLE %d after the line went quiet\n" (st t L.st_rx_idle);
  arm t;
  printf "after rx arm: %d bits, STUFF_ERR %d, SYNC %d\n" (rx_count t) (st t L.st_stuff_err) (st t L.st_sync);
  (* SE0 is both raw lines low in differential mode. *)
  let t = create () in
  mode t (m_rx lor m_diff);
  t.ext <- Some (fun c -> if c >= 10 && c < 20 then 0, 0 else 1, 0);
  let se0 = List.map (List.range 0 25) ~f:(fun _ -> cycle t; st t L.st_se0) in
  print_endline (bits_to_string se0);
  [%expect {|
    STUFF_ERR 1 after seven ones
    buffer holds 32 bits: 11111100101010101010101010101010
    RX_IDLE 1 after the line went quiet
    after rx arm: 0 bits, STUFF_ERR 0, SYNC 0
    0000000001111111111000000
    |}]
;;

(* Reference bit stuffer (ISO 11898-1 for CAN, USB 2.0 section 7.1.9):
   after [n] counted bits insert the complement, which starts a new run. *)
let ref_stuff ~n ~ones bits =
  let out = Queue.create () in
  let last = ref (-1) in
  let cnt = ref 0 in
  List.iter bits ~f:(fun b ->
    Queue.enqueue out b;
    if b = !last then incr cnt else (last := b; cnt := 1);
    if !cnt = n && ((not ones) || b = 1)
    then (
      let s = 1 - b in
      Queue.enqueue out s;
      last := s;
      cnt := 1));
  Queue.to_list out
;;

let ref_nrzi bits =
  let lvl = ref 1 in
  List.map bits ~f:(fun b ->
    if b = 0 then lvl := 1 - !lvl;
    !lvl)
;;

(* Line levels per clock for [levels] sent with a bit period of
   [period *. (1 + err)] clocks and each edge moved by up to [jitter]
   clocks, after [idle] clocks of idle (1). *)
let waveform ~period ~err ~jitter ~seed ~idle levels =
  let st = Random.State.make [| seed |] in
  let p = Float.of_int period *. (1. +. err) in
  let starts =
    List.mapi levels ~f:(fun k _ ->
      let j = if jitter = 0 then 0 else Random.State.int_incl st (-jitter) jitter in
      idle + Float.iround_nearest_exn (Float.of_int k *. p) + j)
    |> Array.of_list
  in
  let lv = Array.of_list levels in
  let last = Array.length lv - 1 in
  fun c ->
    let k = ref (-1) in
    Array.iteri starts ~f:(fun i s -> if s <= c then k := i);
    let v =
      if !k < 0 then 1
      else if !k = last && c > starts.(last) + period
      then 1
      else lv.(!k)
    in
    v, 1 - v
;;

let dpll_case ~name ~nrzi ~err ~jitter =
  let period = 40 in
  let data = random_bits ~seed:7 120 @ List.init 12 ~f:(fun _ -> 1) @ random_bits ~seed:8 60 in
  let t = create () in
  ldiv t period;
  let sof, n, ones, codec, sync_cfg =
    if nrzi
    then usb_sync, 6, true, L.codec_nrzi, usb_sync_cfg
    else (* CAN: idle ones, then the start-of-frame 0. *) [ 0 ], 5, false, L.codec_nrz, (0b11 lsl 16) lor 0b10
  in
  ctrl t ~stuff_n:n ~kind:(if ones then 0 else 2) ~idle_bits:8 ();
  cfg t L.addr_sync sync_cfg;
  let bits = ref_stuff ~n ~ones (sof @ data) in
  let levels = if nrzi then ref_nrzi bits else bits in
  t.ext <- Some (waveform ~period ~err ~jitter ~seed:3 ~idle:(20 * period) levels);
  mode t (m_rx lor m_stuff lor m_sync lor m_codec codec);
  arm t;
  let got = take_bits t (List.length data) in
  let errors = List.count (List.zip_exn got data) ~f:(fun (a, b) -> a <> b) in
  printf
    "%-5s rate %+.0f%% jitter +-%d clocks: %d bits, %d errors, STUFF_ERR %d\n"
    name
    (err *. 100.)
    jitter
    (List.length data)
    errors
    (st t L.st_stuff_err)
;;

let%expect_test "DPLL at +-2% bit rate and with jitter (LDIV 40, USB low speed)" =
  List.iter [ true; false ] ~f:(fun nrzi ->
    let name = if nrzi then "NRZI" else "NRZ" in
    List.iter [ 0.02, 0; -0.02, 0; 0.02, 4; -0.02, 4; 0., 6 ] ~f:(fun (err, jitter) ->
      dpll_case ~name ~nrzi ~err ~jitter));
  [%expect {|
    NRZI  rate +2% jitter +-0 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZI  rate -2% jitter +-0 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZI  rate +2% jitter +-4 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZI  rate -2% jitter +-4 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZI  rate +0% jitter +-6 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZ   rate +2% jitter +-0 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZ   rate -2% jitter +-0 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZ   rate +2% jitter +-4 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZ   rate -2% jitter +-4 clocks: 192 bits, 0 errors, STUFF_ERR 0
    NRZ   rate +0% jitter +-6 clocks: 192 bits, 0 errors, STUFF_ERR 0
    |}]
;;

let%expect_test "without resync edges, a 2% error slips a bit" =
  (* The same receiver on 60 ones with no stuffing: there are no edges to
     resync on, so the sample point drifts 0.8 clocks a bit and the
     receiver reads one 1 too many. Stuffing bounds the run (cases above). *)
  let t = create () in
  ldiv t 40;
  ctrl t ~idle_bits:8 ();
  cfg t L.addr_sync ((0b11 lsl 16) lor 0b10);
  let data = List.init 60 ~f:(fun _ -> 1) @ [ 0; 1; 0 ] in
  t.ext <- Some (waveform ~period:40 ~err:0.02 ~jitter:0 ~seed:1 ~idle:800 (0 :: data));
  mode t (m_rx lor m_sync);
  arm t;
  let got = take_bits t (List.length data) in
  printf "sent     %s
received %s
" (bits_to_string data) (bits_to_string got);
  [%expect {|
    sent     111111111111111111111111111111111111111111111111111111111111010
    received 111111111111111111111111111111111111111111111111111111111111101
    |}]
;;

let%expect_test "a glitch in the middle half of a bit is ignored" =
  let t = create () in
  ldiv t 40;
  ctrl t ~idle_bits:8 ();
  cfg t L.addr_sync ((0b11 lsl 16) lor 0b10);
  let levels = [ 0; 1; 1; 0; 0; 1; 0; 1; 1; 1 ] in
  let clean = waveform ~period:40 ~err:0. ~jitter:0 ~seed:1 ~idle:400 levels in
  (* 2-clock glitches 12 clocks into bits 2 and 4: away from the sample
     point, inside the middle half. *)
  t.ext
  <- Some
       (fun c ->
         let p, n = clean c in
         let in_glitch k = c >= 400 + (k * 40) + 12 && c < 400 + (k * 40) + 14 in
         if in_glitch 2 || in_glitch 4 then 1 - p, 1 - n else p, n);
  mode t (m_rx lor m_sync);
  arm t;
  let got = take_bits t 9 in
  print_endline (bits_to_string got);
  [%expect {| 110010111 |}]
;;
