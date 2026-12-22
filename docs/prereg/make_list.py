"""Build the sealed protocol list for Chameleon's blind challenge v2 (D-31).

Kept outside the repository until the opening (docs/prereg.md). Writes
list.txt next to this file with LF line endings and no BOM, then prints its
SHA-256. Run once: a second run draws a new salt and a new order.
"""

import hashlib
import os
import secrets

HERE = os.path.dirname(os.path.abspath(__file__))

CATALOGUE = 'pysigrok-libsigrokdecode 0.0.2 (entry-point group pysigrok.decoders)'

# Every decoder id in the catalogue, with its classification.
# I = included. Exclusion codes are defined in EXCLUSIONS.
CLASSIFIED = {
    # inputs ['logic']
    'ac97': 'X-RATE', 'am230x': 'I', 'aud': 'I', 'avr_pdi': 'I',
    'caliper': 'I', 'can': 'X-DONE', 'cec': 'I', 'cjtag': 'I',
    'counter': 'X-NOPROTO', 'dali': 'I', 'dcf77': 'I', 'dsi': 'I',
    'em4100': 'I', 'em4305': 'I', 'flexray': 'X-RATE',
    'graycode': 'X-NOPROTO', 'guess_bitrate': 'X-NOPROTO', 'i2c': 'X-DONE',
    'i2s': 'I', 'ieee488': 'X-PINS', 'ir_irmp': 'X-UMBRELLA',
    'ir_nec': 'I', 'ir_rc5': 'I', 'ir_rc6': 'I', 'ir_sirc': 'I',
    'jitter': 'X-NOPROTO', 'jtag': 'X-DONE', 'lfast': 'X-RATE',
    'lpc': 'X-RATE', 'maple_bus': 'X-RATE', 'mcs48': 'X-PINS',
    'mdio': 'I', 'microwire': 'I', 'miller': 'X-NOPROTO', 'morse': 'I',
    'numbers_and_state': 'X-NOPROTO', 'onewire_link': 'I',
    'ook': 'X-NOPROTO', 'parallel': 'X-NOPROTO', 'pjdl': 'I',
    'ps2': 'X-DONE', 'pwm': 'X-NOPROTO', 'qi': 'I', 'rc_encode': 'I',
    'rgb_led_ws281x': 'X-DONE', 'sae_j1850_vpw': 'I', 'sda2506': 'I',
    'sdcard_sd': 'I', 'sdq': 'I', 'seven_segment': 'X-NOPROTO',
    'signature': 'X-NOPROTO', 'sle44xx': 'I', 'spdif': 'X-RATE',
    'spi': 'X-DONE', 'st7735': 'X-SAMEBITS', 'stepper_motor': 'X-NOPROTO',
    'swd': 'X-DONE', 'swim': 'I', 't55xx': 'I', 'timing': 'X-NOPROTO',
    'tdm_audio': 'I', 'tlc5620': 'I', 'uart': 'X-DONE', 'usb_power_delivery': 'I',
    'usb_signalling': 'X-DONE', 'wiegand': 'I', 'xy2_100': 'X-RATE',
    'z80': 'X-PINS',
    # stacked on uart
    'amulet_ascii': 'X-STACK', 'arm_etmv3': 'X-STACK', 'arm_itm': 'X-STACK',
    'arm_tpiu': 'X-STACK', 'dmx512': 'I', 'lin': 'I', 'midi': 'X-STACK',
    'modbus': 'I', 'pan1321': 'X-STACK', 'sbus_futaba': 'X-STACK',
    # stacked on spi
    'ad5626': 'X-STACK', 'ad79x0': 'X-STACK', 'ade77xx': 'X-STACK',
    'adf435x': 'X-STACK', 'adns5020': 'X-STACK', 'adxl345': 'X-STACK',
    'avr_isp': 'X-STACK', 'cc1101': 'X-STACK', 'enc28j60': 'X-STACK',
    'ltc242x': 'X-STACK', 'max7219': 'X-STACK', 'mrf24j40': 'X-STACK',
    'nes_gamepad': 'X-STACK', 'nrf24l01': 'X-STACK', 'nrf905': 'X-STACK',
    'rfm12': 'X-STACK', 'rgb_led_spi': 'X-STACK', 'sdcard_spi': 'X-STACK',
    'spiflash': 'X-STACK', 'ssi32': 'X-STACK', 'st25r39xx_spi': 'X-STACK',
    'x2444m': 'X-STACK',
    # stacked on i2c
    'atsha204a': 'X-STACK', 'ds1307': 'X-STACK', 'edid': 'X-STACK',
    'eeprom24xx': 'X-STACK', 'hdcp': 'X-STACK', 'i2cdemux': 'X-STACK',
    'i2cfilter': 'X-STACK', 'lm75': 'X-STACK', 'ltc26x7': 'X-STACK',
    'mlx90614': 'X-STACK', 'mxc6225xu': 'X-STACK', 'nunchuk': 'X-STACK',
    'pca9571': 'X-STACK', 'rtc8564': 'X-STACK', 'tca6408a': 'X-STACK',
    'xfp': 'X-STACK',
    # stacked on other decoders
    'cfp': 'X-STACK', 'ds2408': 'X-STACK', 'ds243x': 'X-STACK',
    'ds28ea00': 'X-STACK', 'eeprom93xx': 'X-STACK',
    'jtag_ejtag': 'X-STACK', 'jtag_stm32': 'X-STACK',
    'onewire_network': 'X-STACK', 'ook_oregon': 'X-STACK',
    'ook_vis': 'X-STACK', 'pjon': 'X-STACK', 'sipi': 'X-STACK',
    'usb_packet': 'X-STACK', 'usb_request': 'X-STACK',
}

EXCLUSIONS = {
    'X-DONE': 'already has a program in programs/ (rtl-freeze plus firmware)',
    'X-NOPROTO': 'subject is a measurement, a modulation or line code alone, '
                 'or the state of parallel lines, not messages framed in time',
    'X-UMBRELLA': 'one decoder for many unrelated protocols (counting rule)',
    'X-SAMEBITS': 'bit-level framing equals an implemented protocol, '
                  'plus sideband lines only',
    'X-PINS': 'one role needs more than 8 lines',
    'X-RATE': 'no standard-conforming rate at or below 1.5 Mbit/s',
    'X-STACK': 'stacked decoder: a message format or device command set on '
               'a lower protocol, with no pin-level framing of its own '
               '(a break field or a timed gap)',
}

# Included entries: sigrok id -> (protocol, lines, roles).
INCLUDED = {
    'am230x': ('Aosong AM230x / DHTxx single-wire sensor bus', '1 open drain', 'host, sensor'),
    'aud': ('Renesas SH Advanced User Debugger trace port', '6', 'target, debugger'),
    'avr_pdi': ('Atmel AVR XMEGA Program and Debug Interface', '2', 'programmer, target'),
    'caliper': ('Digital caliper 24-bit clocked serial output', '2', 'caliper, reader'),
    'cec': ('HDMI-CEC', '1 open drain', 'initiator, follower'),
    'cjtag': ('IEEE 1149.7 compact JTAG (two wire)', '2', 'probe, target'),
    'dali': ('DALI lighting bus, IEC 62386 forward and backward frames', '1 (TX, RX logic)', 'control device, control gear'),
    'dcf77': ('DCF77 time code (demodulated pulse signal)', '1', 'time source, decoder'),
    'dmx512': ('DMX512-A, ANSI E1.11, with break and mark-after-break', '1', 'controller, receiver'),
    'dsi': ('DSI lighting interface (Manchester, 1200 bit/s)', '1', 'controller, gear'),
    'em4100': ('EM4100 RFID tag data (demodulated, Manchester)', '1', 'tag, reader'),
    'em4305': ('EM4205/EM4305 RFID reader-to-tag commands', '1', 'reader, tag'),
    'i2s': ('Philips I2S audio bus', '3', 'controller, target'),
    'ir_nec': ('NEC infrared remote frame (demodulated)', '1', 'transmitter, receiver'),
    'ir_rc5': ('Philips RC-5 infrared frame (demodulated)', '1', 'transmitter, receiver'),
    'ir_rc6': ('Philips RC-6 infrared frame (demodulated)', '1', 'transmitter, receiver'),
    'ir_sirc': ('Sony SIRC infrared frame (demodulated)', '1', 'transmitter, receiver'),
    'lin': ('LIN bus, ISO 17987, with break and sync field', '1', 'commander, responder'),
    'mdio': ('MDIO / MDC, IEEE 802.3 clause 22 and 45', '2', 'station manager, PHY'),
    'microwire': ('National Semiconductor Microwire', '4', 'controller, device'),
    'modbus': ('Modbus RTU framing by silent intervals', '1', 'client, server'),
    'morse': ('Morse code, ITU-R M.1677', '1', 'sender, receiver'),
    'onewire_link': ('Dallas/Maxim 1-Wire link layer', '1 open drain', 'controller, device'),
    'pjdl': ('PJON PJDL padded jittering data link', '1 open drain', 'node'),
    'qi': ('WPC Qi charger backscatter communication (2 kbit/s biphase)', '1', 'receiver (sender of packets), transmitter'),
    'rc_encode': ('PT2262-style remote control encoder frame', '1', 'encoder, decoder'),
    'sae_j1850_vpw': ('SAE J1850 VPW, 10.4 kbit/s', '1', 'node'),
    'sda2506': ('Siemens SDA 2506 serial EEPROM protocol', '3', 'controller, memory'),
    'sdcard_sd': ('SD card native SD-mode bus (CMD line)', '2 to 6', 'host, card'),
    'sdq': ('TI SDQ single-wire interface', '1 open drain', 'host, device'),
    'sle44xx': ('Siemens/Infineon SLE44xx synchronous memory card', '3', 'reader, card'),
    'swim': ('STM8 Single Wire Interface Module', '1 open drain', 'debugger, target'),
    't55xx': ('Atmel T55xx RFID reader-to-tag commands', '1', 'reader, tag'),
    'tdm_audio': ('Time-division multiplexed audio (TDM)', '3', 'controller, target'),
    'tlc5620': ('TI TLC5620 DAC serial interface', '2 to 4', 'controller, DAC'),
    'usb_power_delivery': ('USB Power Delivery BMC on CC', '1', 'source, sink'),
    'wiegand': ('Wiegand access-control interface', '2', 'reader, controller'),
}


def main():
    included = sorted(k for k, v in CLASSIFIED.items() if v == 'I')
    assert included == sorted(INCLUDED), set(included) ^ set(INCLUDED)
    salt = secrets.token_hex(32)
    key = lambda name: hashlib.sha256((salt + name).encode()).hexdigest()
    order = sorted(included, key=key)
    lines = [
        'Chameleon sealed protocol list, blind challenge v2 (D-31)',
        'Method: docs/prereg.md in the Chameleon-ASIC repository',
        'Catalogue: ' + CATALOGUE,
        'Salt: ' + salt,
        'Order: ascending SHA-256 of the UTF-8 string salt + sigrok id',
        '',
        'Sealed list, in implementation order (%d protocols)' % len(order),
        'n | sigrok id | protocol | lines | roles | sort key',
    ]
    for n, name in enumerate(order, 1):
        proto, pins, roles = INCLUDED[name]
        lines.append('%d | %s | %s | %s | %s | %s'
                     % (n, name, proto, pins, roles, key(name)))
    lines += ['', 'Exclusion codes']
    lines += ['%s: %s' % kv for kv in sorted(EXCLUSIONS.items())]
    lines += ['', 'Classification of every catalogue entry (%d)' % len(CLASSIFIED)]
    lines += ['%s: %s' % kv for kv in sorted(CLASSIFIED.items())]
    text = '\n'.join(lines) + '\n'
    path = os.path.join(HERE, 'list.txt')
    if os.path.exists(path):
        raise SystemExit('list.txt exists; refusing to draw a new salt')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print(hashlib.sha256(text.encode()).hexdigest(), 'list.txt')


if __name__ == '__main__':
    main()
