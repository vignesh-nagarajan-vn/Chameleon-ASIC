/* The feature set "base" has the motion interrupt. Two interrupt pins */
#define CASE "bmi270"
#define ADDRESS 0x68
#define HAS_bosch_bmi270_base 1
#define H_irq_gpios 1
#define CONFIG_BMI270_BUS_I2C 1
#define CONFIG_BMI270_TRIGGER 1
#define CONFIG_BMI270_TRIGGER_GLOBAL_THREAD 1
