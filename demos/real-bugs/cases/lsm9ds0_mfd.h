/* Only the magnetometer, 3.125 Hz at the start, other rates at run time */
#define CASE "lsm9ds0_mfd"
#define ADDRESS 0x1D
#define CONFIG_LSM9DS0_MFD_MAGN_ENABLE 1
#define CONFIG_LSM9DS0_MFD_MAGN_SAMPLING_RATE_RUNTIME 1
#define CONFIG_LSM9DS0_MFD_MAGN_SAMPLING_RATE_3_125 1
#define CONFIG_LSM9DS0_MFD_MAGN_FULL_SCALE_2 1
