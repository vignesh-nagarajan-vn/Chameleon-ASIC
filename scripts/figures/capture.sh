#!/usr/bin/env bash
# Copy the bench so no dump, simulator build or results file races another job.
set -euo pipefail
dest=$1
mkdir "$dest/test"
cp -r test/{Makefile,tb.v,sram_model,*.py} "$dest/test/"
ln -s "$PWD"/{src,tools,programs,bringup} "$dest/"
cd "$dest/test"
for test in chip_uart_tx_sigrok chip_spi_controller chip_i2c_controller chip_usb_ls_data0 chip_can_tx; do
    make -s sim SIM_BUILD=build_figures COCOTB_TEST_FILTER="$test$" WAVES=1
    grep -q "name=\"$test\"" results.xml
    ! grep -Eq '<(skipped|failure|error)' results.xml || exit 1
    fst2vcd -f tb.fst -o "../$test.vcd"
done
