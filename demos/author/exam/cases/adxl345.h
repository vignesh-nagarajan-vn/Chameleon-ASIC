/* 100 Hz, and the pin for interrupts connected */
#define CASE "adxl345"
#define ADDRESS 0x1D
#define P_odr ADXL345_DT_ODR_100
#define H_int2_gpios 1
#define CONFIG_ADXL345_TRIGGER 1
#define CONFIG_ADXL345_TRIGGER_GLOBAL_THREAD 1
#include <zephyr/dt-bindings/sensor/adxl345.h>
