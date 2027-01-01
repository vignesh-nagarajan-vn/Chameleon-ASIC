/* The SoC of demos/i2c-block for Zephyr. Two upstream I2C drivers take this from the soc.h of the
   chips that they were written for. */
#ifndef HELD_SOC_H
#define HELD_SOC_H

/* i2c_litex_litei2c.c: how LiteX reads and writes a register. Zephyr's own file, and the two settings
   that it wants from the Kconfig of LiteX's SoCs */
#define CONFIG_LITEX_CSR_DATA_WIDTH 32
#define CONFIG_LITEX_CSR_ORDERING_BIG 1
#include <soc/litex/common/soc.h>

/* i2c_sifive.c: the clock of the I2C controller */
#define SIFIVE_PERIPHERAL_CLOCK_FREQUENCY CONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC

#endif
