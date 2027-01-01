# The Certificate

A certificate says: these are all the states one engine can be in when it issues an instruction of this program, and these are the times that follow. The explorer writes it. [checker.py](checker.py) accepts or rejects it. The checker was written from [docs/isa.md](../../docs/isa.md), [docs/architecture.md](../../docs/architecture.md) and this page, by a session that saw neither the explorer nor the RTL.

Everything outside the engine is free: host words, pins, flags, lanes, `CYCLES`, and every memory word that is not in `constants` or `cells`.

## 1. The File

JSON, one object, packed with gzip.

| Key | Contents |
|---|---|
| `program` | Name, for messages |
| `base`, `words` | Address of the first word, and the 32-bit words of the program, data words included |
| `config` | `entry`, `wrap_bottom`, `wrap_top`, `div` (16.8), `out_right`, `in_right`, `pull_bits`, `push_bits` (8, 16, 32), `autopull`, `autopush`, `side_base`, `side_count`, `out_base`, `in_base` |
| `pads` | The output pads this engine drives. Each is `{"pad": name, "src": k or null, "oe": m or null, "od": true or false}`: the value comes from engine pin `k` and the enable from the output enable of engine pin `m`. `null` means a constant or another source: as `src` a fixed value, as `oe` always enabled |
| `filters` | 8 numbers: the glitch filter in clocks of the pin on each engine input |
| `cells` | Addresses of words in `words` that the program itself changes and that the states follow, in increasing order, none of them in `constants`. Assumption: nobody else writes them |
| `constants` | Addresses whose word in `words` may be used as the result of an `LD`. Assumption: nobody else writes them |
| `loose_stores` | Addresses of `ST` instructions whose target address the states do not bound. Assumption: they hit neither code nor `constants` nor `cells` |
| `states`, `next` | Section 2 and 3 |
| `polls` | Section 5 |
| `times` | Section 6 |

Instructions are always named by their absolute address. Code is assumed constant, as `constants` is.

## 2. A State

A state stands for every engine state that fits it, at the tick where the instruction at `pc` is issued for the first time. It is a list of 23 entries:

```
[pc, xv,xk, yv,yk, osrv,osrk,osrn, isrv,isrk,isrn, z,c,t, stack, tmov,tmok, lsel, outv,outk, oev,oek, cells]
```

- `..v` is a value and `..k` a mask of known bits. A bit with `k` = 0 can be anything, and then its `v` bit is 0. Widths: `x`, `y`, `tmo` 16, `osr`, `isr` 32, `out`, `oe` 8.
- `osrn`, `isrn`: `osr_bits` and `isr_bits`, 0 to 32, or -1 for unknown.
- `z`, `c`, `t`, `lsel`: 0, 1, or 2 for unknown.
- `stack`: a list of return addresses, the oldest first.
- `cells`: a flat list, value and known mask (32 bits) of each address in the key `cells`, in that order.

`states[0]` has to cover the start: `pc` = `entry`, everything else 0, the stack empty. Output values and enables are 0, as after a chip reset. Each cell has the value that `words` gives it.

## 3. Outcomes and Cover

Running the instruction of a state has one or more **outcomes**. An outcome is the state at the next issue (or none, if the engine halts), the number of ticks, and what happened. `next[i]` lists the indices of the states that follow `states[i]`. For each `i`:

1. Every outcome is covered by the union of the states in `next[i]`. An outcome with unknown bits may be covered by several states together: split an unknown bit, flag or count where needed.
2. Every state in `next[i]` meets at least one outcome: same `pc`, same stack, and no bit (cells included), flag or count that both know and that differs.

Then, by induction, the list holds every state the engine can reach. The **graph** has an edge from `i` to each `j` in `next[i]` for every outcome that `j` meets, with that outcome's ticks and events.

### How precise an outcome must be

A checker that loses more than this rejects good certificates. One that claims more than this must be right about it.

- **Bits.** Shifts, `AND`, `OR`, `XOR`, `MOV` with its operations, `IN` and `OUT` work bit by bit. `AND` with a known 0 gives a known 0, `OR` with a known 1 a known 1.
- **Sums.** With `m` = unknown mask, `v` = value: for `a + b`: `sm = am + bm`, `sv = av + bv`, `sigma = sm + sv`, `chi = sigma ^ sv`, `mu = chi | am | bm`, result value `sv & ~mu`, unknown `mu`, cut to 16 bits. For `a - b`: `dv = av - bv`, `alpha = dv + am`, `beta = dv - bm`, `chi = alpha ^ beta`, `mu = chi | am | bm`, value `dv & ~mu`, unknown `mu`, cut to 16 bits.
- **Carry.** `C` of `ADD`, `SUB` and `CMP` is known if the smallest and largest values of both sides decide it. `C` of a shift is the bit shifted out. A shift by an unknown amount leaves result, `Z` and `C` unknown.
- **Zero.** If `Z` is not decided by the result, an ALU instruction has two outcomes, `Z` = 1 and `Z` = 0. With `Z` = 1, the result is all zeros. For `CMP` and `SUB` with `Z` = 1, both sides were equal, so the known bits of each hold for both. For `AND` with a known number `n` as source and `Z` = 1, the result is 0. `CMP` keeps its registers, with that knowledge added when `Z` = 1. If a case is impossible it is no outcome.
- **Branches.** A condition that the state does not decide gives two outcomes. `!x`, `!y`, `x--`, `y--`: where the register is 0, it is known to be 0. Where it is not 0 and exactly one of its bits is unknown and all others are known 0, that bit is 1. `x--` and `y--` then subtract 1 as above. `x!=y` not true: both registers get the known bits of both. `z`, `c`, `t` and their opposites: the flag is known afterwards. `osre`: with `osrn` = -1 both are possible, and where it holds `osrn` is 0. `pin`, `flag`, `lane`, `txe`, `rxf`: both outcomes, nothing learned.
- **`PULL`.** All data bits unknown, `osrn` = `PULL_BITS`. With `OUT_RIGHT` = 0 the low `32 - PULL_BITS` bits are known 0. `noblock` has a second outcome: `osrn` = 0, `OSR` unchanged. Automatic pull the same way, when `osrn` is 0. With `osrn` = -1 and `AUTOPULL`, there are two outcomes, with and without a pull.
- **Counts.** `osrn` = -1 stays -1 through `OUT`, and `isrn` = -1 through `IN`. With `isrn` = -1 and `AUTOPUSH` there are two outcomes for `IN`, with and without a push.
- **`WAIT` with a timeout.** Two outcomes, `T` = 0 and `T` = 1. `WAIT ticks` with a known `X` takes `X` ticks, and with a timeout and a known `TMO` the smaller of both, with `T` = 1 only if `X` > `TMO`.
- **`LD`.** If the address register has at most 8 unknown bits and every possible address is in `constants` or `cells`, there is one outcome for each possible value of the register, with that value known, and with the word from `words`, or the cell's known bits. With base `abs` there is one address. If not, the loaded bits are unknown. `LD pc` with unknown bits cannot be followed: reject.
- **`OUT pc`, `MOV pc`** with at most 8 unknown bits among the lowest 10: one outcome for each address. With more: reject.
- **`MOV` from `status`.** `Z`, `C`, `T` and `OSRE` are known as the state knows them, the other bits are unknown.
- **`IN` and `MOV` from pins, lane, `crc`, `cycles`:** the bits are unknown. Above 8 bits, pins read 0. `MOV` from the lane status has 8 unknown bits, the rest 0.
- **Counted loop.** `JMP x--` or `y--` to its own address with a fully known register of value `v`: this may be taken as one outcome of `(v + 1) * (1 + delay)` ticks, after which the register is 0xFFFF and the program goes on behind the jump. This is the form that the certificates use.
- **Halts.** `HALT`, a reserved word, `CALL` with two entries and `RET` with none end the engine. That is an outcome without a next state. If a `CALL` or `RET` has an undecided condition, the other case still goes on.
- **Stores.** For each `ST`: the possible target addresses are those of `X` or `Y` plus the offset, if at most 8 bits of the register are unknown. With more, or if one of them is a code word or in `constants`, the instruction's address has to be in `loose_stores`. Code words are the addresses of all states' `pc`. If there is exactly one possible target and it is a cell, the cell gets the stored value with its known bits (`ST x` has zeros above, `xy` has `Y` above `X`, `pins` has 8 unknown bits and zeros above, `cycles` is unknown). If a cell is one of several possible targets, all its bits become unknown. A store in `loose_stores` changes no cell, except that with one known target that is a cell it is written as usual.
- An address outside `words`: reject if it is executed.

## 4. Time and Pins

An instruction is **issued** at tick `i` and **completes** at tick `c`. The next one is issued at `c + 1 + delay`. `c` is `i`, except:

- `LD` and `ST`: `c = i + 1`.
- `WAIT ticks` with a known `X`: `c = i + X`, or less with a timeout (section 3).
- The counted loop: one outcome with its own number of ticks. Its jump completes at the last turn.
- An instruction that can **stall**. Its `c` can be any tick from `i` on, and the clock for what follows starts at `c`. These are blocking `PULL` and `PUSH`, `OUT` when it pulls automatically, `IN` when it pushes automatically, every `WAIT` except `ticks` with a known `X`, `OUT lane`, `IN lane` and `LANE crc emit`. Call them **waits**. They count with a stall of 0, with one exception: a `WAIT` that ends by its timeout with a known `TMO` completes at `c = i + TMO`. `WAIT ticks` with an unknown `X`, or with a timeout and an unknown `TMO`, is a wait too.

Side-set acts at tick `i` (part `s`). The instruction's own pin write acts at tick `c` (part `o`), and does not touch the pins that its side-set drives.

**Level of a pad**, from `out` bit `k` and `oe` bit `m`: with `od` false: the value if the enable is 1, `z` if it is 0. With `od` true: 0 if the enable is 1 and the value is 0, else `z`. `src` = null: a fixed value that never changes. `oe` = null: enable 1. If an unknown bit matters, the level is unknown.

An **edge** is a moment (an address and a part, written `"12s"` or `"12o"`) at which the instruction writes `out` bit `k` or `oe` bit `m` of a pad, and the level before and the level after are not both known and equal. So an edge can also be a place where the level only may change, such as a data bit. The writes are: side-set pins; `SET pins` and `SET pindirs`, the bits in the mask; `OUT pins` and `OUT pindirs`, `min(n, 8)` pins from `OUT_BASE`; `MOV pins` and `MOV pindirs`, all 8.

## 5. Polls

A program can also wait by asking again and again. A **quiet cycle** is a cycle of the graph without a wait and without an edge. In this order:

1. Take the strongly connected parts of the graph without the transitions that contain a wait or an edge. In each part that has a cycle, take the addresses of `JMP`, `CALL` and `RET` with a condition `pin`, `!pin`, `flag`, `!flag`, `lane`, `!lane`, `txe` or `rxf` in states of this part that have a transition inside the part. They are polls. Their kind is that word without `!`.
2. Treat every execution of a poll as a wait that completes at once. Look for quiet cycles again. In each part with a cycle take the addresses of states with at least two transitions that go to different states, at least one of them inside the part. They are polls of kind `memory` if a state of the part is an `LD`, else `data`.
3. Treat these as waits as well. A quiet cycle that is left has no way out and no edge. It is allowed.

`polls` maps the address (as a string) to `[kind, period]`. `period` is the largest number of ticks from one execution of a poll to the next execution of any poll, over the transitions that do not contain another wait or an edge and stay inside the part of step 1 or 2 where it was found. It is `null` if there is no such path, or if the part has a cycle without a poll in it, because then there is no longest one.

From here on, "wait" includes the polls.

## 6. Times

Keys of waits: the address as a string. For a `WAIT` with a timeout, `"12"` if it completes by its condition and `"12!"` by its timeout (the outcome's `T`). `"start"` is the first issue of the program.

Every entry is `[a, b]` in ticks. `a` is the shortest and `b` the longest way in the graph, and `b` is `null` if there is no longest one. Waits count as in section 4.

| Table | Key, key | From | To |
|---|---|---|---|
| `since_wait` | edge, wait | Completion of the wait, or `start` | The edge, with no other wait completed in between |
| `since_last` | edge, wait or edge | Completion of the wait, `start`, or the edge | The edge, with no other wait completed and no other edge in between |
| `arrive` | address, wait | Completion of the wait, or `start` | The issue of a wait, of a poll, of `PULL noblock`, of `PUSH noblock`, or of a jump on `txe` or `rxf`, with no other wait completed in between |
| `take1` | address, address | Completion of a take | Issue of the next ask. Only `[a]` |
| `take2` | address, address | Completion of a take | Issue of the second ask behind it, with one take in between. Only `[a]` |
| `give2` | address, address | Completion of a give | Issue of the second give or full-check behind it, with one give in between. Only `[a]` |

- A **take** is a `PULL` (either kind, also if a `noblock` finds nothing) or an `OUT` that pulls automatically. An **ask** is a take or a jump on `txe`.
- A **give** is a `PUSH` of either kind, or an `IN` that pushes automatically. A **full-check** is a jump on `rxf`.
- In `take1`, `take2` and `give2` the way may go through any other waits. They count 0 ticks, or `TMO` for a timeout. `take1` ends at the first ask of either kind. `take2` passes jumps on `txe` until the take in between, and ends at the first ask behind that take. `give2` does the same with gives and jumps on `rxf`.
- Order inside one instruction: side-set edge at `i`, then the wait completes at `c`, then the own edge at `c`. So the own edge of an instruction that stalls is 0 ticks after its own wait, and its side-set edge is measured from the wait before. Two edges of an instruction that does not stall are 0 ticks apart.
- An instruction that is a wait and that is issued again later in a cycle is measured like any other pair.

`times` also has `clocks`, with the same three first tables (`since_wait`, `since_last`, `arrive`) in clocks. `n` ticks last from `4 * floor(n * div / 256)` to `4 * ceil(n * div / 256)` clocks, with `div` at least 256. So `[a, b]` becomes `[4 * floor(a * div / 256), 4 * ceil(b * div / 256)]`, and `null` stays.

And `times.lane`, a list of `[p, l, bits, ticks]`, sorted: `p` and `l` are two `OUT lane` or `LANE crc emit` instructions that can follow each other with no other one of them in between. `bits` is the `n` of `p`, or 0 for a `crc emit`. `ticks` is the longest way from the completion of `p` to the issue of `l`, with waits counted as in section 4, and `null` if there is no longest one.

## 7. What the Checker Says

`accept`, or `reject` with the first reason. It recomputes `polls` and all of `times` from `states` and `next` and compares them for equality, entry by entry. It trusts nothing in the file except what sections 1 to 3 call an assumption.

```bash
python3 formal/ontime/checker.py FILE.json.gz [FILE...]
```
