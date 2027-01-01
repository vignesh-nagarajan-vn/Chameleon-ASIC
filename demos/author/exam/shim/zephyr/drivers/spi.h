/* A driver for two buses names its SPI pins in a form that later lost an argument. The
   device here is on I2C, so the form is never used. */
#include_next <zephyr/drivers/spi.h>
#undef SPI_DT_SPEC_INST_GET
#define SPI_DT_SPEC_INST_GET(...)  {0}
