#include "../../real-bugs/cases/bq274xx.h"
#define k_uptime_get() ((int64_t)(k_cycle_get_32() / 60000))
