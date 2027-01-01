#include "kernel.h"

#define THREADS 6
#define STACK   128             /* words */

struct context {
	uint32_t sp, ra, s[12];
};

struct thread {
	struct context context;
	uint32_t wake;
	struct thread *next;            /* in the list of a mutex */
	uint8_t used, blocked;
};

static struct thread threads[THREADS];
static uint32_t stacks[THREADS][STACK] __attribute__((aligned(16), section(".stacks")));
static struct thread *running = &threads[0];    /* main() is thread 0 */
static uint32_t time_now;

void switch_context(struct context *from, struct context *to);
void thread_begin(void);        /* calls s0 */
void busy_wait_us(uint32_t us);

__asm__(
	".text\n.globl switch_context\n.type switch_context, @function\nswitch_context:\n"
	"sw sp, 0(a0)\n sw ra, 4(a0)\n sw s0, 8(a0)\n sw s1, 12(a0)\n sw s2, 16(a0)\n sw s3, 20(a0)\n"
	"sw s4, 24(a0)\n sw s5, 28(a0)\n sw s6, 32(a0)\n sw s7, 36(a0)\n sw s8, 40(a0)\n sw s9, 44(a0)\n"
	"sw s10, 48(a0)\n sw s11, 52(a0)\n"
	"lw sp, 0(a1)\n lw ra, 4(a1)\n lw s0, 8(a1)\n lw s1, 12(a1)\n lw s2, 16(a1)\n lw s3, 20(a1)\n"
	"lw s4, 24(a1)\n lw s5, 28(a1)\n lw s6, 32(a1)\n lw s7, 36(a1)\n lw s8, 40(a1)\n lw s9, 44(a1)\n"
	"lw s10, 48(a1)\n lw s11, 52(a1)\n"
	"ret\n.size switch_context, . - switch_context\n"
	".type thread_begin, @function\nthread_begin:\n.cfi_startproc\n.cfi_undefined ra\n"
	"jalr s0\n j .\n.cfi_endproc\n.size thread_begin, . - thread_begin\n");

uint32_t ticks(void)
{
	return time_now;
}

int thread_self(void)
{
	return running - threads;
}

/* The next thread that can run, in turn. If all of them sleep, time goes on. */
static void schedule(void)
{
	struct thread *from = running;
	int at = running - threads;

	for (;;) {
		uint32_t nearest = UINT32_MAX;

		for (int i = 1; i <= THREADS; i++) {
			struct thread *t = &threads[(at + i) % THREADS];

			if (!t->used || t->blocked) {
				continue;
			}
			if (t->wake <= time_now) {
				running = t;
				if (t != from) {
					switch_context(&from->context, &t->context);
				}
				return;
			}
			if (t->wake < nearest) {
				nearest = t->wake;
			}
		}
		busy_wait_us((nearest - time_now) * TICK_US);
		time_now = nearest;
	}
}

void thread_start(void (*entry)(void))
{
	threads[0].used = 1;
	for (int i = 1; i < THREADS; i++) {
		struct thread *t = &threads[i];

		if (!t->used) {
			t->used = 1;
			t->wake = time_now;
			t->context.sp = (uint32_t)&stacks[i][STACK];
			t->context.ra = (uint32_t)thread_begin;
			t->context.s[0] = (uint32_t)entry;
			return;
		}
	}
}

void thread_sleep(uint32_t n)
{
	threads[0].used = 1;
	running->wake = time_now + n;
	schedule();
}

void mutex_lock(struct mutex *m)
{
	if (!m->owner) {
		m->owner = running;
		return;
	}
	running->next = 0;
	if (m->first) {
		m->last->next = running;
	} else {
		m->first = running;
	}
	m->last = running;
	running->blocked = 1;
	schedule();             /* comes back as the owner */
}

void mutex_unlock(struct mutex *m)
{
	struct thread *t = m->first;

	m->owner = t;
	if (t) {
		m->first = t->next;
		t->blocked = 0;
		t->wake = time_now;
	}
}
