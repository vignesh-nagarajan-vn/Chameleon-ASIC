/* A case file has these two. Each returns 0 or what the driver returned. */
#ifndef BOARD_H
#define BOARD_H

int prepare(void);      /* what has to come before, and is right */
int call(void);         /* the call that shows the bug */
int later(void);        /* what the program does afterwards. A case may leave it out */

#endif
