/* RIOT's pins. None is connected here, so nothing ever interrupts. */
#ifndef PERIPH_GPIO_H
#define PERIPH_GPIO_H
typedef unsigned int gpio_t;
#define GPIO_UNDEF        (0xFFFFFFFFu)
#define GPIO_PIN(x, y)    ((x) << 4 | (y))
enum { GPIO_IN, GPIO_FALLING, GPIO_RISING };
typedef void (*gpio_cb_t)(void *arg);
static inline int gpio_init_int(gpio_t pin, int mode, int flank, gpio_cb_t cb, void *arg) { return 0; }
#endif
