/* Three random programs, one in each thread. lines.py writes them, and gives the priorities. */
#include <zephyr/kernel.h>

int main_a(void), main_b(void), main_c(void);

static atomic_t left = ATOMIC_INIT(3);

/* GDB has a breakpoint here */
__noinline void all_finished(void)
{
	for (;;) {
		__asm__ volatile("");
	}
}

static void finished(void)
{
	if (atomic_dec(&left) == 1) {
		all_finished();
	}
	k_thread_suspend(k_current_get());
}

void finished_a(void) { finished(); }
void finished_b(void) { finished(); }
void finished_c(void) { finished(); }

static void run(void *entry, void *unused1, void *unused2)
{
	((int (*)(void))entry)();
	finished();
}

K_THREAD_DEFINE(a, 4096, run, main_a, NULL, NULL, PRIORITY_A, 0, 0);
K_THREAD_DEFINE(b, 4096, run, main_b, NULL, NULL, PRIORITY_B, 0, 0);
K_THREAD_DEFINE(c, 4096, run, main_c, NULL, NULL, PRIORITY_C, 0, 0);
