/* Shim: a kernel with one thread and no scheduler.

   A sleep is a loop, 1000 times shorter than the driver asks for, to save
   simulation time. The device models need no time. Delays inside i2c_bitbang.c
   are not changed. A semaphore and a mutex count, and taking one that is not
   there returns an error, because nobody could give it. Work runs at once.
   A thread is refused by the linker: no driver here needs one. */
#ifndef SHIM_KERNEL_H
#define SHIM_KERNEL_H

#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <string.h>
#include <zephyr/device.h>
#include <zephyr/types.h>
#include <zephyr/sys/__assert.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/util.h>
#include <zephyr/sys/time_units.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/clock.h>          /* k_timeout_t. A tick is a microsecond */

uint32_t k_cycle_get_32(void);
void shim_sleep(uint32_t us);

#define K_NO_WAIT       ((k_timeout_t){0})
#define K_FOREVER       ((k_timeout_t){-1})
#define K_NSEC(ns)      K_USEC((ns) / 1000)
#define K_USEC(us)      ((k_timeout_t){(us)})
#define K_MSEC(ms)      K_USEC((ms) * 1000)
#define K_SECONDS(s)    K_USEC((s) * 1000000)
#define K_TIMEOUT_ABS_MS(ms)  K_NO_WAIT                 /* the board has been on for long */

#define k_sleep(t)      shim_sleep((t).ticks)
#define k_msleep(ms)    shim_sleep((ms) * 1000u)
#define k_usleep(us)    shim_sleep(us)
#define k_busy_wait(us) shim_sleep(us)


struct k_sem { unsigned int count, limit; };
#define K_SEM_MAX_LIMIT UINT_MAX
#define Z_SEM_INITIALIZER(name, count_, limit_) {.count = count_, .limit = limit_}
static inline int k_sem_init(struct k_sem *s, unsigned int count, unsigned int limit)
{
	s->count = count;
	s->limit = limit;
	return 0;
}
static inline int k_sem_take(struct k_sem *s, k_timeout_t t)
{
	if (s->count == 0) {
		return -EAGAIN;
	}
	s->count--;
	return 0;
}
static inline void k_sem_give(struct k_sem *s) { s->count += s->count < s->limit; }

struct k_mutex { unsigned int held; };
static inline int k_mutex_init(struct k_mutex *m) { m->held = 0; return 0; }
static inline int k_mutex_lock(struct k_mutex *m, k_timeout_t t) { m->held++; return 0; }
static inline int k_mutex_unlock(struct k_mutex *m) { m->held--; return 0; }

struct k_spinlock { int unused; };
typedef int k_spinlock_key_t;
static inline k_spinlock_key_t k_spin_lock(struct k_spinlock *l) { return 0; }
static inline void k_spin_unlock(struct k_spinlock *l, k_spinlock_key_t key) { }

struct k_work;
typedef void (*k_work_handler_t)(struct k_work *work);
struct k_work { k_work_handler_t handler; };
struct k_work_delayable { struct k_work work; };
#define K_WORK_DEFINE(name, fn) struct k_work name = {.handler = fn}
static inline void k_work_init(struct k_work *w, k_work_handler_t fn) { w->handler = fn; }
static inline int k_work_submit(struct k_work *w) { w->handler(w); return 1; }
static inline void k_work_init_delayable(struct k_work_delayable *w, k_work_handler_t fn) { w->work.handler = fn; }
static inline int k_work_schedule(struct k_work_delayable *w, k_timeout_t t) { return k_work_submit(&w->work); }

struct k_timer { k_timeout_t period; };
#define K_TIMER_DEFINE(name, expired, stopped) struct k_timer name
static inline void k_timer_start(struct k_timer *timer, k_timeout_t t, k_timeout_t period) { timer->period = t; }
static inline uint32_t k_timer_status_sync(struct k_timer *timer) { k_sleep(timer->period); return 1; }

struct k_thread { int unused; };
typedef struct k_thread *k_tid_t;
typedef void (*k_thread_entry_t)(void *, void *, void *);
#define K_KERNEL_STACK_MEMBER(name, size) char name[1]
#define K_THREAD_STACK_SIZEOF(name)       sizeof(name)
#define K_PRIO_COOP(n)                    (n)
k_tid_t k_thread_create(struct k_thread *, char *, size_t, k_thread_entry_t, void *, void *, void *, int, uint32_t,
			k_timeout_t);
int k_thread_name_set(k_tid_t, const char *);

static inline unsigned int arch_irq_lock(void) { return 0; }
static inline void arch_irq_unlock(unsigned int key) { }
static inline bool k_is_in_isr(void) { return false; }

#endif
