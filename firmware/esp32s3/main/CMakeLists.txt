set(MSS_ROOT ${CMAKE_CURRENT_LIST_DIR}/../../..)
set(MSS_APP "bench" CACHE STRING "bench (render cost, no sound) or player (I2S output)")
set(MSS_SONGS "" CACHE STRING "SMF / SMAF files embedded in the firmware")
set(songs_c ${CMAKE_CURRENT_BINARY_DIR}/songs.c)
execute_process(COMMAND ${CMAKE_COMMAND} -DOUT=${songs_c} "-DSONGS=${MSS_SONGS}"
                        -P ${CMAKE_CURRENT_LIST_DIR}/../embed.cmake)

include(${MSS_ROOT}/cmake/mss_sources.cmake)
mss_read_source_names(${MSS_ROOT} MSS_SOURCE_NAMES)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${MSS_ROOT}/mss.mk)
list(TRANSFORM MSS_SOURCE_NAMES PREPEND ${MSS_ROOT}/src/ OUTPUT_VARIABLE MSS_SOURCES)

idf_component_register(
    SRCS ${MSS_APP}.c ${songs_c} ${MSS_SOURCES}
    INCLUDE_DIRS . .. ${MSS_ROOT}/include
    REQUIRES esp_timer esp_system esp_driver_i2s)
