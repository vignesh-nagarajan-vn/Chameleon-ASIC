/* The random programs end here. GDB has a breakpoint on it. */
void finished(void)
{
	for (;;) {
	}
}

/* There is no C library, and the compiler may ask for this one. */
void *memcpy(void *to, const void *from, unsigned int count)
{
	volatile char *into = to;
	const char *source = from;

	while (count--) {
		*into++ = *source++;
	}
	return to;
}
