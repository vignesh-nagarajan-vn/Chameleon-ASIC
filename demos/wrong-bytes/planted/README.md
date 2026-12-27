Mistakes made on purpose, for the controls of [run.sh](../run.sh). `build.sh` applies each patch to a copy of the driver.

- `pmsa003i-sum.patch`: the driver no longer compares the checksum. The runs must find wrong values that come without an error.
- `pmsa003i-length.patch`: the driver believes the length in the frame. The replay must find a read outside the buffer.
