/* Shim: NuttX with one thread and no scheduler, as ../../shim/zephyr/kernel.h is for
   Zephyr. All other headers of this folder include only this one. The headers of the
   I2C calls and of the drivers are NuttX's own, from the commit of the driver.

   A sleep is a loop, 1000 times shorter than the driver asks for. A lock counts.
   Memory comes from one block and is never given back. Nobody interrupts. */
#ifndef SHIM_NUTTX_H
#define SHIM_NUTTX_H

#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define FAR
#define CODE
#define OK     0
#define ERROR  (-1)
#define begin_packed_struct
#define end_packed_struct  __attribute__((packed))
#define NAME_MAX 32

typedef int32_t ssize_t, off_t;
typedef uint64_t clock_t;
struct timespec { int64_t tv_sec; long tv_nsec; };

#define DEBUGASSERT(x)     ((void)(x))
#define DEBUGVERIFY(x)     ((void)(x))
#define snerr(...)         ((void)0)
#define snwarn(...)        ((void)0)
#define sninfo(...)        ((void)0)
#define gpioerr(...)       ((void)0)
#define gpioinfo(...)      ((void)0)
#define UNUSED(x)          ((void)(x))
#define MIN(a, b)          ((a) < (b) ? (a) : (b))
#define nitems(a)          (sizeof(a) / sizeof((a)[0]))
#define container_of(p, type, member)  ((type *)((char *)(p) - offsetof(type, member)))

/* Locks, threads and work */
typedef struct { int held; } mutex_t;
static inline int nxmutex_init(mutex_t *m) { m->held = 0; return 0; }
static inline int nxmutex_destroy(mutex_t *m) { return 0; }
static inline int nxmutex_lock(mutex_t *m) { m->held++; return 0; }
static inline int nxmutex_unlock(mutex_t *m) { m->held--; return 0; }
typedef struct { int count; } sem_t;
static inline int nxsem_init(sem_t *s, int shared, unsigned int count) { s->count = count; return 0; }
static inline int nxsem_destroy(sem_t *s) { return 0; }
static inline int nxsem_post(sem_t *s) { s->count++; return 0; }
static inline int nxsem_wait(sem_t *s) { return s->count ? s->count--, 0 : -EAGAIN; }

typedef int (*xcpt_t)(int irq, void *context, void *arg);
#define SCHED_PRIORITY_DEFAULT 100
struct work_s { int unused; };
struct wdog_s { int unused; };
#define HPWORK 0
int work_queue(int queue, struct work_s *work, void (*worker)(void *), void *arg, clock_t delay);
int kthread_create(const char *name, int priority, int stack, int (*entry)(int, char **), char *const argv[]);

/* Time and memory */
void nuttx_sleep(uint32_t us);
#define nxsig_usleep(us)    nuttx_sleep(us)
#define nxsched_usleep(us)  nuttx_sleep(us)
static inline int clock_systime_timespec(struct timespec *ts) { *ts = (struct timespec){0}; return 0; }
void *kmm_zalloc(size_t n);
#define kmm_malloc(n)       kmm_zalloc(n)
static inline void kmm_free(void *p) { }

/* For the thread that kthread_create() does not start */
#define snprintf(...)               ((void)0)
#define strtoul(text, end, base)    0ul

/* Files */
struct inode { void *i_private; };
struct file { struct inode *f_inode; off_t f_pos; };
struct pollfd;
struct file_operations {
	int (*open)(struct file *);
	int (*close)(struct file *);
	ssize_t (*read)(struct file *, char *, size_t);
	ssize_t (*write)(struct file *, const char *, size_t);
	off_t (*seek)(struct file *, off_t, int);
	int (*ioctl)(struct file *, int, unsigned long);
	void *poll, *unlink;
};
int register_driver(const char *path, const struct file_operations *fops, int mode, void *priv);
#define _SNIOC(n)   (0x0a00 | (n))
#define _I2CIOC(n)  (0x2100 | (n))

/* The bus of the board */
struct i2c_master_s;
struct i2c_master_s *nuttx_bus(void);

#endif
