/* Shim: a touch that nobody listens to. cf1133.h has the settings of the screen */
#pragma once
#include <zephyr/device.h>
#include <zephyr/kernel.h>

#define INPUT_BTN_TOUCH 0x14a
#define input_report_key(dev, code, value, sync, timeout, ...) ((void)(value))
#define input_work_submit(work) k_work_submit(work)
