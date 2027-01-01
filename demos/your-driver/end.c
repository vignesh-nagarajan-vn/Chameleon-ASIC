/* Below your file: the start, and the few C library functions that a compiler may call. */
#include <stddef.h>

void app(void);

void finished(void)
{
	for (;;) {
	}
}

int main(void)
{
	app();
	finished();
	return 0;
}

void *memset(void *to, int value, size_t n)
{
	for (char *p = to; n--;) {
		*p++ = value;
	}
	return to;
}

void *memcpy(void *to, const void *from, size_t n)
{
	const char *q = from;

	for (char *p = to; n--;) {
		*p++ = *q++;
	}
	return to;
}

int memcmp(const void *a, const void *b, size_t n)
{
	for (const unsigned char *p = a, *q = b; n--; p++, q++) {
		if (*p != *q) {
			return *p - *q;
		}
	}
	return 0;
}
