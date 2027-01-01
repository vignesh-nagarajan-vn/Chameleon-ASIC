/* The front panel of a machine: a display, buttons, and what it remembers. */
#ifndef PANEL_H
#define PANEL_H

#include <stdint.h>

#define LATER (-11)             /* a part is not ready yet. Ask again */

struct panel {
	uint8_t brightness;     /* 0 to 255. The display gets it from show() */
	uint8_t page;
	uint8_t language;
	uint8_t volume;
};

extern struct panel panel;

/* Each starts one part. 0, LATER, or another error. */
int display_start(void);
int power_start(void);
int light_start(void);
int resume_start(void);
int settings_start(void);

void show(void);                /* sends what has changed to the display */
void buttons(void);             /* reads the keys, and changes the panel */

#endif
