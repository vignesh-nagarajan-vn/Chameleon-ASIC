/* A battery of 1800 mAh with 3.8 V and chemistry B. The gauge comes with chemistry A */
#define CASE "bq27427"
#define ADDRESS 0x55
#define P_design_voltage 3800
#define P_design_capacity 1800
#define P_taper_current 45
#define P_terminate_voltage 3000
#define P_zephyr_lazy_load 0
#define H_chemistry_id 1
#define P_chemistry_id BQ27427_CHEM_ID_B
#include <zephyr/dt-bindings/sensor/bq274xx.h>
