#define CASE "cf1133"
#define ADDRESS 0x20
#define CONFIG_INPUT_CF1133_PERIOD_MS 10
#define k_timer_init(timer, expired, stopped) ((void)(expired))        /* nobody touches the screen */
