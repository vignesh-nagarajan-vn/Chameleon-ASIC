/* A compiler may call these for a large array. */
void *memset(void *to, int value, unsigned int n)
{
	for (unsigned int k = 0; k < n; k++) {
		((unsigned char *) to)[k] = value;
	}
	return to;
}
