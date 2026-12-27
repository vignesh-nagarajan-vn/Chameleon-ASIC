/* One message on the bus of the replay (replay.cpp) */
#include <stdint.h>
int replay_transfer(uint16_t address, int read, int restart, uint8_t *buf, uint32_t len);
