#include <stmpe811.h>
#include <stmpe811_params.h>
#include "../board.h"

static stmpe811_t panel;

static void on_touch(void *arg) { }

int prepare(void) { return 0; }

int call(void) { return stmpe811_init(&panel, &stmpe811_params[0], on_touch, 0); }
