# One program of demos/i2c-block with the kernel of Zephyr. ../build.sh calls this.
#   CASE     poll, sleep, dma or others: which device tree and settings (cases/CASE.overlay, .conf)
#   PROGRAM  the C files of the program, with their folder, separated by ;
cmake_minimum_required(VERSION 3.20.0)

list(APPEND SOC_ROOT ${CMAKE_CURRENT_LIST_DIR})
list(APPEND BOARD_ROOT ${CMAKE_CURRENT_LIST_DIR})
list(APPEND DTS_ROOT ${CMAKE_CURRENT_LIST_DIR})
set(BOARD held)
set(CONF_FILE ${CMAKE_CURRENT_LIST_DIR}/prj.conf)
list(APPEND EXTRA_CONF_FILE ${CMAKE_CURRENT_LIST_DIR}/cases/${CASE}.conf)
set(DTC_OVERLAY_FILE ${CMAKE_CURRENT_LIST_DIR}/cases/${CASE}.overlay)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(held)

# The drivers of ours
target_sources_ifdef(CONFIG_I2C_LOCKED app PRIVATE drivers/i2c_locked.c)
target_sources_ifdef(CONFIG_I2C_HELD_DMA app PRIVATE drivers/i2c_dma.c)

target_sources(app PRIVATE ${PROGRAM})
