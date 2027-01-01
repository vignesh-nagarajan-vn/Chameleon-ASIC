/* More names, for an inline function in the header of the ADC. Nothing here calls it. */
#include_next <zephyr/rtio/rtio.h>
#ifndef EXAM_RTIO_H
#define EXAM_RTIO_H

#include <stdint.h>

#define RTIO_PRIO_NORM 0
typedef uint32_t rtio_sqe_handle_t;
struct rtio_sqe { void *userdata; };
void rtio_sqe_prep_read_multishot(struct rtio_sqe *, const struct rtio_iodev *, int8_t, void *);
int rtio_sqe_copy_in_get_handles(struct rtio *, const struct rtio_sqe *, rtio_sqe_handle_t *, int);
struct rtio_sqe *rtio_sqe_acquire(struct rtio *);
rtio_sqe_handle_t rtio_sqe_handle(struct rtio *, const struct rtio_sqe *);
int rtio_submit(struct rtio *, uint32_t);

#endif
