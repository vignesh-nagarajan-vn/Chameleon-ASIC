/* 0.1 ohm, 100 uA for each step (the binding's example), the other defaults */
#define CASE "ina219"
#define ADDRESS 0x40
#define P_lsb_microamp 100
#define P_shunt_milliohm 100
#define P_brng 1
#define P_pg 3
#define P_badc 3
#define P_sadc 3
#define CHANNELS SENSOR_CHAN_VOLTAGE, SENSOR_CHAN_VSHUNT, SENSOR_CHAN_POWER, SENSOR_CHAN_CURRENT
