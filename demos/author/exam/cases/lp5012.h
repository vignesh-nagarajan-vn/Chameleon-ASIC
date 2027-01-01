/* Two LEDs of three colours. The devicetree names the one on output 1 first */
#define CASE "lp5012"
#define ADDRESS 0x14
#define HAS_ti_lp5012 1
#define P_log_scale_en 0
#define P_max_curr_opt 0
#define CHILDREN first, second
#define first_label "first"
#define first_index 1
#define first_color_mapping {1, 2, 3}
#define first_color_mapping_len 3
#define second_label "second"
#define second_index 0
#define second_color_mapping {1, 2, 3}
#define second_color_mapping_len 3
