/* Shim: requests through RTIO, a queue of the kernel. CONFIG_SENSOR_ASYNC_API is
   off, and no case uses them. The names are here so that a driver compiles. */
#ifndef SHIM_RTIO_H
#define SHIM_RTIO_H

struct rtio_iodev_sqe;
struct rtio { int unused; };
struct rtio_iodev { int unused; };
#define RTIO_DEFINE(name, sqes, cqes)   static struct rtio name
#undef I2C_DT_IODEV_DEFINE
#define I2C_DT_IODEV_DEFINE(name, node) static struct rtio_iodev name

#endif
