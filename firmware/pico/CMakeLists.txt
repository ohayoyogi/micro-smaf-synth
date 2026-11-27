# Render-cost benchmark for RP2040 / RP2350 (output over USB serial).
#
#   cmake -S firmware/pico -B build-pico -DPICO_SDK_PATH=~/pico-sdk -DPICO_PLATFORM=rp2350 \
#         -DPICO_BOARD=pico2 [-DMSS_SONGS="a.mmf;b.mid"]
#   cmake --build build-pico
#
# Flash build-pico/mss_bench.uf2 and open the USB serial port. Press any key to run again.
#
# mss_player.uf2 plays the embedded clips through an I2S amplifier (BCLK GP4, LRC GP5, DIN GP6;
# defaults 24 kHz, mono render to both channels; -DMSS_RATE=, -DMSS_CHANNELS=, -DMSS_LEVEL_SHIFT=, -DMSS_PIN_BCLK=, -DMSS_PIN_DIN=, -DFW_SYS_KHZ= to change).
# RP2040 example: -DPICO_PLATFORM=rp2040 -DPICO_BOARD=waveshare_rp2040_zero
cmake_minimum_required(VERSION 3.16)
include(pico_sdk_import.cmake)
project(mss_pico_fw C CXX ASM)
set(CMAKE_C_STANDARD 11)
pico_sdk_init()

set(MSS_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../..)
set(MSS_SONGS "" CACHE STRING "SMF / SMAF files embedded in the firmware")
set(FW_SYS_KHZ "" CACHE STRING "system clock in kHz (empty: the SDK default)")
set(MSS_RAM "" CACHE STRING "keep engine data in RAM (data) or data and the inner loops (all); empty: leave everything in flash")

set(songs_c ${CMAKE_CURRENT_BINARY_DIR}/songs.c)
set(songs_list "${MSS_SONGS}")
add_custom_command(
    OUTPUT ${songs_c}
    COMMAND ${CMAKE_COMMAND} -DOUT=${songs_c} "-DSONGS=${songs_list}" -P ${CMAKE_CURRENT_SOURCE_DIR}/embed.cmake
    DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/embed.cmake ${MSS_SONGS}
    VERBATIM)

add_library(mss STATIC
    ${MSS_ROOT}/src/mss.c ${MSS_ROOT}/src/engine.c ${MSS_ROOT}/src/smf.c
    ${MSS_ROOT}/src/smaf.c ${MSS_ROOT}/src/tables.c ${MSS_ROOT}/src/drum.c ${MSS_ROOT}/src/profile_default.c ${MSS_ROOT}/src/gm_bank.c ${MSS_ROOT}/src/embedded.c ${MSS_ROOT}/src/voice.c ${MSS_ROOT}/src/pcm.c ${MSS_ROOT}/src/tone.c ${MSS_ROOT}/src/profile.c)
target_include_directories(mss PUBLIC ${MSS_ROOT}/include)
target_compile_options(mss PRIVATE -O2 -Wall -Wextra)
if(MSS_RAM STREQUAL "data" OR MSS_RAM STREQUAL "all")
    target_compile_definitions(mss PRIVATE MSS_RAM_DATA)
endif()
if(MSS_RAM STREQUAL "all")
    target_compile_definitions(mss PRIVATE MSS_RAM_CODE)
endif()

add_executable(mss_bench bench.c ${songs_c})
target_include_directories(mss_bench PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(mss_bench mss pico_stdlib)
if(FW_SYS_KHZ)
    target_compile_definitions(mss_bench PRIVATE FW_SYS_KHZ=${FW_SYS_KHZ})
endif()
pico_enable_stdio_usb(mss_bench 1)
pico_enable_stdio_uart(mss_bench 0)
pico_add_extra_outputs(mss_bench)

add_executable(mss_player player.c ${songs_c})
target_include_directories(mss_player PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(mss_player mss pico_stdlib pico_multicore hardware_pio hardware_dma hardware_vreg)
pico_generate_pio_header(mss_player ${CMAKE_CURRENT_SOURCE_DIR}/audio_i2s.pio)
foreach(opt FW_SYS_KHZ MSS_RATE MSS_CHANNELS MSS_LEVEL_SHIFT MSS_PIN_BCLK MSS_PIN_DIN)
    if(${opt})
        target_compile_definitions(mss_player PRIVATE ${opt}=${${opt}})
    endif()
endforeach()
pico_enable_stdio_usb(mss_player 1)
pico_enable_stdio_uart(mss_player 0)
pico_add_extra_outputs(mss_player)
