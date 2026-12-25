# IR IRMP

Public draw #37, group (a): not done.

The sigrok decoder only passes samples to IRMP, a separate native library. The Python
package that this repository uses does not have it, and the pass rule needs that decoder.
So nothing here could be scored, and no program was written for it.

It is not a limit of the chip. Four infrared programs are in this repository:
`ir_nec`, `ir_rc5`, `ir_rc6` and `ir_sirc` have the same kind of pulse timing.
