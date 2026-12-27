/* Shim: the log is two counters. A driver that logs an error and returns none
   can then be told from one that says nothing. */
#ifndef SHIM_LOG_H
#define SHIM_LOG_H

#include <zephyr/sys/util.h>

extern unsigned int logged_errors, logged_warnings;

#define LOG_MODULE_REGISTER(...)       extern unsigned int logged_errors
#define SHIM_LOG(count, ...)           do { count; } while (0)
#define LOG_ERR(...)                   SHIM_LOG(logged_errors++)
#define LOG_WRN(...)                   SHIM_LOG(logged_warnings++)
#define LOG_INF(...)                   SHIM_LOG((void)0)
#define LOG_DBG(...)                   SHIM_LOG((void)0)
#define LOG_ERR_DEVICE_NOT_READY(dev)  LOG_ERR()

#endif
