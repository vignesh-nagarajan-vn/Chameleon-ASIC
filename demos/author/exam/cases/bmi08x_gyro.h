/* The gyroscope of a BMI088 with 1000 degrees per second, second in the list
   2000, 1000, 500, 250, 125, and bandwidth number 2 of its list */
#define CASE "bmi08x_gyro"
#define ADDRESS 0x68
#define ENUMS 1
#define P_gyro_fs 1000
#define E_gyro_fs 1
#define E_gyro_hz 2
#define P_data_sync 0
#define CONFIG_BMI08X_GYRO_TRIGGER_NONE 1
#define CONFIG_BMI08X_I2C_WRITE_BURST_SIZE 16
