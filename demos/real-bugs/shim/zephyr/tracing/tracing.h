/* Shim: nothing is traced. */
#define SYS_PORT_TRACING_FUNC(...)       do { } while (0)
#define SYS_PORT_TRACING_FUNC_ENTER(...) do { } while (0)
#define SYS_PORT_TRACING_FUNC_EXIT(...)  do { } while (0)
#define sys_port_trace_gpio_fire_callbacks_enter(...) do { } while (0)
#define sys_port_trace_gpio_fire_callback(...)        do { } while (0)
