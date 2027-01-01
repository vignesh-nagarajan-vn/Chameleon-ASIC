#include <nuttx/config.h>
#include <nuttx/ioexpander/ioexpander.h>
#include <nuttx/ioexpander/tca64xx.h>
#include "board.h"

static struct tca64_config_s config = {.address = 0x20, .part = TCA6416_PART, .frequency = 400000};
static struct ioexpander_dev_s *pins;

int prepare(void)
{
	pins = tca64_initialize(nuttx_bus(), &config);
	return pins ? 0 : -1;
}

int call(void) { return IOEXP_SETOPTION(pins, 5, IOEXPANDER_OPTION_INVERT, (void *)IOEXPANDER_VAL_INVERT); }
