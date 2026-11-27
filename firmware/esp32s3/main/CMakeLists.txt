set(MSS_ROOT ${CMAKE_CURRENT_LIST_DIR}/../../..)
set(MSS_APP "bench" CACHE STRING "bench (render cost, no sound) or player (I2S output)")
set(MSS_SONGS "" CACHE STRING "SMF / SMAF files embedded in the firmware")
set(songs_c ${CMAKE_CURRENT_BINARY_DIR}/songs.c)
execute_process(COMMAND ${CMAKE_COMMAND} -DOUT=${songs_c} "-DSONGS=${MSS_SONGS}"
                        -P ${CMAKE_CURRENT_LIST_DIR}/../embed.cmake)

idf_component_register(
    SRCS ${MSS_APP}.c ${songs_c}
         ${MSS_ROOT}/src/mss.c ${MSS_ROOT}/src/engine.c ${MSS_ROOT}/src/smf.c
         ${MSS_ROOT}/src/smaf.c ${MSS_ROOT}/src/tables.c ${MSS_ROOT}/src/drum.c ${MSS_ROOT}/src/profile_default.c ${MSS_ROOT}/src/gm_bank.c ${MSS_ROOT}/src/embedded.c ${MSS_ROOT}/src/voice.c ${MSS_ROOT}/src/pcm.c ${MSS_ROOT}/src/tone.c ${MSS_ROOT}/src/profile.c
    INCLUDE_DIRS . .. ${MSS_ROOT}/include
    REQUIRES esp_timer esp_system esp_driver_i2s)
