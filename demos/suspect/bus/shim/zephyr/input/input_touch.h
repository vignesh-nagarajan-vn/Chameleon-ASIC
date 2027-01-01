#pragma once
#include <zephyr/input/input.h>

struct input_touchscreen_common_config { uint32_t screen_width, screen_height; };
#define INPUT_TOUCH_STRUCT_CHECK(config)
#define INPUT_TOUCH_DT_INST_COMMON_CONFIG_INIT(inst) {.screen_width = 320, .screen_height = 480}
#define input_touchscreen_report_pos(dev, x, y, timeout, ...) ((void)(x), (void)(y))
