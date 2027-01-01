/* A very small kernel: threads that run until they wait. */
#ifndef KERNEL_H
#define KERNEL_H

#include <stdint.h>

#define TICK_US 20

struct mutex {
	struct thread *owner;
	struct thread *first, *last;    /* who waits, in order */
};

/* A new thread. It starts when the one that runs now waits for the first time. */
void thread_start(void (*entry)(void));

/* Wait for some ticks. The other threads run meanwhile. */
void thread_sleep(uint32_t ticks);

/* Ticks since the start. */
uint32_t ticks(void);

/* The number of the thread that runs. */
int thread_self(void);

void mutex_lock(struct mutex *m);
void mutex_unlock(struct mutex *m);

#endif
