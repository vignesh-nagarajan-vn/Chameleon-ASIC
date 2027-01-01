/* The same with RTIO, Zephyr's queues for transfers. rtio_submit() returns, and for most drivers a worker
   thread of Zephyr makes the transfer. It waits, but it is not who asked. */
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/rtio/rtio.h>

I2C_IODEV_DEFINE(eeprom, DT_NODELABEL(i2c0), 0x51);
RTIO_DEFINE(queue, 4, 4);
static uint8_t bytes[] = { 0x20, 1, 2, 3, 4, 5 };

static void sender(void *a, void *b, void *c)
{
	for (;;) {
		struct rtio_sqe *entry = rtio_sqe_acquire(&queue);
		struct rtio_cqe *answer;

		rtio_sqe_prep_write(entry, &eeprom, RTIO_PRIO_NORM, bytes, sizeof(bytes), NULL);
		entry->iodev_flags |= RTIO_IODEV_I2C_STOP;
		rtio_submit(&queue, 0);                 /* this line is not on any stack */
		k_sleep(K_MSEC(5));
		while ((answer = rtio_cqe_consume(&queue)) != NULL) {
			rtio_cqe_release(&queue, answer);
		}
	}
}

K_THREAD_DEFINE(sender_thread, 1024, sender, NULL, NULL, NULL, 4, 0, 0);
