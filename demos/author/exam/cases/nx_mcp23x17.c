#include <nuttx/config.h>
#include <nuttx/ioexpander/ioexpander.h>
#include <nuttx/ioexpander/mcp23x17.h>
#include "board.h"

static struct mcp23x17_config_s config = {.address = 0x20, .frequency = 400000};
static struct ioexpander_dev_s *pins;

int prepare(void)
{
	pins = mcp23x17_initialize(nuttx_bus(), &config);
	return IOEXP_SETDIRECTION(pins, 3, IOEXPANDER_DIRECTION_OUT);
}

int call(void) { return IOEXP_WRITEPIN(pins, 3, true); }
