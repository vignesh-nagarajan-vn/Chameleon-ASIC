/* What the devicetree says about the LED driver: an LP5012 at 0x14 with four lamps of three colours. */
#define CASE "lp5012"
#define ADDRESS 0x14
#define HAS_ti_lp5012 1
#define P_log_scale_en 0
#define P_max_curr_opt 0
#define CHILDREN a, b, c, d
#define a_label "porch left"
#define a_index 0
#define b_label "porch right"
#define b_index 1
#define c_label "battery"
#define c_index 2
#define d_label "door"
#define d_index 3
#define a_color_mapping {1, 2, 3}
#define b_color_mapping {1, 2, 3}
#define c_color_mapping {1, 2, 3}
#define d_color_mapping {1, 2, 3}
#define a_color_mapping_len 3
#define b_color_mapping_len 3
#define c_color_mapping_len 3
#define d_color_mapping_len 3
