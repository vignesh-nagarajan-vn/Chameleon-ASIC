/* Calls of the C library that ../../wrong-bytes/target.c does not have. */
#include <stddef.h>

int memcmp(const void *a, const void *b, size_t n)
{
	const unsigned char *p = a, *q = b;

	for (; n--; p++, q++) {
		if (*p != *q) {
			return *p - *q;
		}
	}
	return 0;
}
