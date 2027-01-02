/* Which line of i2c-tools makes which transfer? Asked without a debugger: gcc -shared -fPIC shim.c, then
   LD_PRELOAD. It stands before ioctl(), does the call, and notes it in $SHIM with the return addresses
   that glibc's backtrace() finds. addr2line turns these into lines afterwards (others.py). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <link.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int address, out = -1;

static void hex(char *to, const unsigned char *from, int n)
{
	for (int k = 0; k < n; k++)
		sprintf(to + 2 * k, "%02x", from[k]);
	if (!n)
		sprintf(to, "-");
}

int ioctl(int fd, unsigned long request, ...)
{
	static int (*real)(int, unsigned long, ...);
	char bytes[8300], text[9000];
	void *at[32];
	va_list more;
	void *argument;
	int result;

	va_start(more, request);
	argument = va_arg(more, void *);
	va_end(more);
	if (!real)
		real = (int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl");
	if (request == I2C_SLAVE || request == I2C_SLAVE_FORCE)
		address = (long)argument;
	result = real(fd, request, argument);
	if (request != I2C_RDWR && request != I2C_SMBUS)
		return result;
	if (out < 0)
		out = open(getenv("SHIM"), O_WRONLY | O_APPEND | O_CREAT, 0644);
	int n = sprintf(text, "call %d", result), deep = backtrace(at, 32);
	struct link_map *map;
	Dl_info info;

	for (int k = 0; k < deep; k++)          /* inside the program, not in a library. 1 back: the call itself */
		if (dladdr1(at[k], &info, (void **)&map, RTLD_DL_LINKMAP) && info.dli_fname && !strstr(info.dli_fname, ".so"))
			n += sprintf(text + n, " %lx", (unsigned long)((ElfW(Addr))at[k] - map->l_addr - 1));
	n += sprintf(text + n, "\n");
	if (write(out, text, n) < 0)
		exit(9);
	if (request == I2C_RDWR) {
		struct i2c_rdwr_ioctl_data *all = argument;

		for (unsigned k = 0; k < all->nmsgs; k++) {
			hex(bytes, all->msgs[k].buf, all->msgs[k].len);
			n = sprintf(text, "message %d %d %s\n", all->msgs[k].addr, all->msgs[k].flags & 1, bytes);
			if (write(out, text, n) < 0)
				exit(9);
		}
	} else {
		struct i2c_smbus_ioctl_data *one = argument;

		hex(bytes, one->data ? one->data->block : 0, one->data ? sizeof *one->data : 0);
		n = sprintf(text, "smbus %d %d %d %d %s\n", address, one->read_write, one->command, one->size, bytes);
		if (write(out, text, n) < 0)
			exit(9);
	}
	return result;
}
