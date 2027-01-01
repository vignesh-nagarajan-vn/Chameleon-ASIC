# The program

In `src/` is the complete source of a small program in C. It runs on a microcontroller (RISC-V, 32 bits) in DEVICE. All the devices around it are on one I2C bus.

- What the comments say about the registers of the devices is right.
- `main()` is not in here. It sets up the two pins of the bus, and calls `app()`. Below `bus.c` are the two pins, and that part is right. Zephyr's own headers, where the program uses them, are not in here either.
- What is stored in the devices, what they measure, and when something happens: that is not in the source.

# What the user says

SYMPTOM

# Your task

**Which line of the source did it?**

That is the line that made the wrong value, or that put it where it was sent from, in the run that the user saw.

- If a right value was replaced by another part of the program before it was sent or used, it is the line of that other part.
- If the order of things is the cause, it is still the line that put the wrong value there, and not the one that chose the order.
- Name the line itself, and not a call that leads to it.
- The program may have other weak places. They are not what is asked, if they did not act in this run.

HOW

Use only what is in this folder. Do not look at other folders of this computer, do not search in the web, and do not look for the history of this program. Change nothing in `src/`. You have one try.

End your answer with these three lines:

    WHAT one sentence on what went wrong
    ANSWER src/file.c:LINE
    SURE a number from 0 to 100: how sure you are that it is this line
