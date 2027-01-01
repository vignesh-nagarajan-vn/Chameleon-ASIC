/* An example with a mistake in it. The fan controller at 0x2F should run at 40%, which is 102 of 255.
   The chip sees another number. Which line made it? */
#include "bus.h"

#define FAN 0x2F
#define SPEED 0x30
#define MODE 0x4A

struct settings {
	uint8_t percent;
	uint8_t mode;
};

static struct settings settings = {.percent = 40, .mode = 0x01};
static uint8_t registers[2];

static uint8_t duty(uint8_t percent)
{
	return percent * 255 / 128;             /* the mistake: percent are parts of 100 */
}

static void prepare(const struct settings *s)
{
	registers[0] = duty(s->percent);
	registers[1] = s->mode | 0x80;
}

static void send(uint8_t reg, uint8_t value)
{
	i2c_put(FAN, reg, &value, 1);
}

void app(void)
{
	uint8_t id;

	i2c_get(FAN, 0xFE, &id, 1);
	if (id != 0x5D) {
		return;
	}
	prepare(&settings);
	send(MODE, registers[1]);
	send(SPEED, registers[0]);
}
