/* Shim: a log that keeps the last message, for the bench and for a person in GDB. */
#ifndef SHIM_LOG_H
#define SHIM_LOG_H

#include <zephyr/sys/util.h>

extern const char *volatile last_error;

#define LOG_MODULE_REGISTER(...)       extern const char *volatile last_error
#define LOG_MODULE_DECLARE(...)        extern const char *volatile last_error
#define SHIM_LOG(text, ...)            do { last_error = text; } while (0)
#define LOG_ERR(...)                   SHIM_LOG(__VA_ARGS__, 0)
#define LOG_WRN(...)                   do { } while (0)
#define LOG_INF(...)                   do { } while (0)
#define LOG_DBG(...)                   do { } while (0)
#define LOG_HEXDUMP_DBG(...)           do { } while (0)
#define LOG_ERR_DEVICE_NOT_READY(dev)  LOG_ERR("device not ready")

#endif
