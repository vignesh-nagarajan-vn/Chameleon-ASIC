/* The shim of the first exam, with the time since the start, and with what
   adc_context.h of Zephyr needs to compile. No case starts a conversion, so nothing of
   that runs. */
#include_next <zephyr/kernel.h>
#ifndef EXAM_KERNEL_H
#define EXAM_KERNEL_H

static inline int64_t k_uptime_get(void) { return k_cycle_get_32() / 60000; }
static inline unsigned int k_sem_count_get(struct k_sem *s) { return s->count; }

#define k_timer_init(timer, expired, stopped)  ((void)(expired))
#define k_timer_stop(timer)                    ((void)(timer))
#define k_timer_user_data_set(timer, data)     ((void)(data))
#define k_timer_user_data_get(timer)           ((void *)0)
struct k_poll_signal { int result; };
#define k_poll_signal_raise(signal, value)     ((signal)->result = (value))

#endif
