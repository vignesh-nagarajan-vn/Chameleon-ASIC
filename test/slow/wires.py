"""Which chip tests have a line with a pull-up, which pins it is on, and how late its rising edge may be.

The pins come from watch.py (`watch.jsonl` on the branch slow-wires-data): a pad that pulls its own input low, never
drives it high, and that something else pulls low too. docs/slow-wires.md says why the others are left out.

LATE is the time from the release of the line to the moment when the slowest input that is allowed sees a 1, in us.
A wire is a resistor that charges a capacitor. It reaches 70 % of the supply after 1.204 RC. A rise time from 30 to
70 % is 0.847 RC, and one from 10 to 90 % is 2.197 RC. So the factors are 1.421 and 0.548."""
UIO = 8                                                                 # inputs and drivers 8 to 15 are uio
FROM_30_70, FROM_10_90, FROM_RC = 1.421, 0.548, 1.204

LATE = {                                                                # us, and is it a limit of a document
    'I2C 100 kHz': (1.0 * FROM_30_70, True),
    'I2C 400 kHz': (0.3 * FROM_30_70, True),
    'I2C 1 MHz': (0.12 * FROM_30_70, True),
    'HDMI-CEC': (250 * FROM_10_90, True),
    'LIN': (5 * FROM_RC, True),
    'SWIM': (0.1, True),
    'DALI': (25.0, True),
    # No limit found. 4.7 kOhm and 400 pF, the most that I2C allows on a bus, or 1 kOhm and 50 pF for a short wire
    # between two pins of the chip.
    'a pull-up of 4.7 kOhm and 400 pF': (4.7e3 * 400e-12 * 1e6 * FROM_RC, False),
    'a pull-up of 1 kOhm and 50 pF': (1e3 * 50e-12 * 1e6 * FROM_RC, False),
    'a pull-up of 1 kOhm and 400 pF': (1e3 * 400e-12 * 1e6 * FROM_RC, False),
}
BUS, SHORT, STRONG = list(LATE)[-3:]


def pad(*n):
    return [UIO + k for k in n], [UIO + k for k in n]


def i2c(scl=pad(0), sda=pad(1)):
    """The limit depends on the rate, and run.py measures that in each test."""
    return dict(limit='I2C', scale=1, wires={'SCL': scl, 'SDA': sda})


def four():
    """The breakpoints: the chip sits in the cable, with a bus on each side."""
    names = ('SCL to the controller', 'SDA to the controller', 'SCL to the devices', 'SDA to the devices')
    return dict(limit='I2C', scale=1, wires={n: pad(k) for k, n in enumerate(names)})


def i2c_limit(rate):
    """A program for 100 kHz runs up to 117 kHz in its test, so there is 20 % of room. A slower mode is harder."""
    return 'I2C 100 kHz' if rate <= 120e3 else 'I2C 400 kHz' if rate <= 480e3 else 'I2C 1 MHz'


def one(limit, scale, wire=pad(0), name='line', **more):
    return dict(limit=limit, scale=scale, wires={name: wire}, **more)


UI01 = dict(scl=([0], [8]), sda=([1], [9]))                             # the pads pull, ui_in[0] and [1] read
MODULES = {
    'test_i2c_controller_chip': i2c(**UI01),
    'test_i2c_target_chip': i2c(**UI01),
    'test_indep_i2c_controller_chip': i2c(),
    'test_indep_i2c_target_chip': i2c(),
    'test_atsha204a_chip': i2c(), 'test_ds1307_chip': i2c(), 'test_edid_chip': i2c(),
    'test_eeprom24xx_chip': i2c(), 'test_cross_eeprom24xx_chip': i2c(**UI01),
    'test_hdcp_chip': i2c(), 'test_lm75_chip': i2c(), 'test_ltc26x7_chip': i2c(),
    'test_mlx90614_chip': i2c(), 'test_mxc6225xu_chip': i2c(), 'test_nunchuk_chip': i2c(),
    'test_pca9571_chip': i2c(), 'test_rtc8564_chip': i2c(), 'test_tca6408a_chip': i2c(),
    'test_xfp_chip': i2c(),
    'test_i2c_break_chip': four(), 'test_cross_i2c_break_chip': four(),
    'test_onewire_link_chip': one(BUS, 1, tests={'chip_onewire_overdrive': (STRONG, 1), 'chip_onewire_negative': (STRONG, 1)}),
    'test_cross_onewire_link_chip': one(BUS, 1),
    'test_onewire_network_chip': one(BUS, 15, pad(0, 4)), 'test_ds2408_chip': one(BUS, 15, pad(0, 4)),
    'test_ds243x_chip': one(BUS, 15, pad(0, 4)), 'test_ds28ea00_chip': one(BUS, 15, pad(0, 4)),
    'test_sdq_chip': one(BUS, 15, pad(0, 1), tests={'chip_sdq_nominal_rate': (BUS, 1)}),
    'test_cross_sdq_chip': one(BUS, 15),
    'test_cec_chip': one('HDMI-CEC', 250, pad(0, 1)), 'test_cross_cec_chip': one('HDMI-CEC', 250),
    'test_lin_chip': one('LIN', 12, ([0], [0])), 'test_cross_lin_chip': one('LIN', 12),
    'test_swim_chip': one('SWIM', 1), 'test_cross_swim_chip': one('SWIM', 1),
    'test_am230x_chip': one(BUS, 7.5, ([0], [8])), 'test_cross_am230x_chip': one(BUS, 7.5, pad(0, 1)),
    'test_ps2_chip': dict(limit=BUS, scale=1, wires={'CLK': ([0], [8]), 'DATA': ([1], [9])}),
    'test_indep_ps2_chip': dict(limit=BUS, scale=1, wires={'CLK': pad(0), 'DATA': pad(1)}),
    'test_sle44xx_chip': one(BUS, 8, pad(1, 2), tests={'chip_sle44xx_real_rate': (BUS, 1)}),
    'test_cross_sle44xx_chip': one(BUS, 8),
    # The chip drives this one high itself, but the memory only pulls it low.
    'test_sda2506_chip': one(BUS, 10), 'test_cross_sda2506_chip': one(BUS, 10),
    'test_can_node_chip': one(SHORT, 1, ([0, 8, 9], [8, 9])),
    # Added after the first full run had started: a reader showed that the rule takes it.
    'test_indep_can_chip': one(SHORT, 1, ([8, 9, 10], [9, 10])),
}
