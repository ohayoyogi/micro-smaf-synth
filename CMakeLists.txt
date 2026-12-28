# SPDX-License-Identifier: MIT
cmake_minimum_required(VERSION 3.16)
project(micro-smaf-synth VERSION 0.0.1 LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

# Tests, tools and install rules default to ON only when this is the top-level project.
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    set(MSS_TOP_LEVEL ON)
else()
    set(MSS_TOP_LEVEL OFF)
endif()

option(MSS_SANITIZE "Build with AddressSanitizer and UBSan" OFF)
option(MSS_BUILD_TESTS "Build the tests" ${MSS_TOP_LEVEL})
option(MSS_BUILD_TOOLS "Build the host tools" ${MSS_TOP_LEVEL})
option(MSS_INSTALL "Generate the install rules" ${MSS_TOP_LEVEL})

# The source list lives in mss.mk, shared with GNU make consumers.
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/mss_sources.cmake)
mss_read_source_names(${CMAKE_CURRENT_SOURCE_DIR} MSS_SOURCE_NAMES)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/mss.mk)
list(TRANSFORM MSS_SOURCE_NAMES PREPEND ${CMAKE_CURRENT_SOURCE_DIR}/src/ OUTPUT_VARIABLE MSS_SOURCES)

add_library(mss STATIC ${MSS_SOURCES})
add_library(mss::mss ALIAS mss)
target_include_directories(mss PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>)
target_compile_options(mss PRIVATE -Wall -Wextra -Wpedantic)

if(MSS_SANITIZE)
    target_compile_options(mss PUBLIC -fsanitize=address,undefined -fno-omit-frame-pointer)
    target_link_options(mss PUBLIC -fsanitize=address,undefined)
endif()

if(MSS_BUILD_TESTS)
    enable_testing()
    add_executable(test_api tests/test_api.c)
    target_link_libraries(test_api PRIVATE mss)
    target_compile_options(test_api PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME api COMMAND test_api)
    add_executable(test_builtin tests/test_builtin.c)
    target_link_libraries(test_builtin PRIVATE mss)
    target_compile_options(test_builtin PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME builtin COMMAND test_builtin "${CMAKE_CURRENT_SOURCE_DIR}/profiles/nijishizuku.mspf")

    add_executable(test_voice tests/test_voice.c)
    target_link_libraries(test_voice PRIVATE mss m)
    target_compile_options(test_voice PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME voice COMMAND test_voice)

    add_executable(test_seq tests/test_seq.c)
    target_link_libraries(test_seq PRIVATE mss)
    target_compile_options(test_seq PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME seq COMMAND test_seq)

    add_executable(test_smaf tests/test_smaf.c)
    target_link_libraries(test_smaf PRIVATE mss)
    target_compile_options(test_smaf PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME smaf COMMAND test_smaf)

    add_executable(test_limiter tests/test_limiter.c)
    target_link_libraries(test_limiter PRIVATE mss)
    target_compile_options(test_limiter PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME limiter COMMAND test_limiter)

    add_executable(test_drum_range tests/test_drum_range.c)
    target_link_libraries(test_drum_range PRIVATE mss)
    target_compile_options(test_drum_range PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME drum_range COMMAND test_drum_range)

    add_executable(test_old_class tests/test_old_class.c)
    target_link_libraries(test_old_class PRIVATE mss m)
    target_compile_options(test_old_class PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME old_class COMMAND test_old_class)

    add_executable(mutate_main tests/fuzz/mutate_main.c tests/fuzz/fuzz_load.c)
    target_link_libraries(mutate_main PRIVATE mss)
    target_compile_options(mutate_main PRIVATE -Wall -Wextra -Wpedantic)
    file(GLOB MSS_FUZZ_SEEDS "${CMAKE_CURRENT_SOURCE_DIR}/examples/*.mmf" "${CMAKE_CURRENT_SOURCE_DIR}/tests/fuzz/seeds/*.mmf")
    file(GLOB MSS_FUZZ_REGRESS "${CMAKE_CURRENT_SOURCE_DIR}/tests/fuzz/regress/*.bin")
    add_test(NAME fuzz_smoke COMMAND mutate_main -n 10000 -s 1 ${MSS_FUZZ_SEEDS})
    if(MSS_FUZZ_REGRESS)
        add_test(NAME fuzz_regress COMMAND mutate_main -r ${MSS_FUZZ_REGRESS})
    endif()

    add_executable(test_loop tests/test_loop.c)
    target_link_libraries(test_loop PRIVATE mss)
    target_compile_options(test_loop PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME loop COMMAND test_loop)

    add_executable(test_tone tests/test_tone.c)
    target_link_libraries(test_tone PRIVATE mss)
    target_compile_options(test_tone PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME tone COMMAND test_tone)

    find_program(MSS_GNU_MAKE NAMES gmake make)
    set(mss_make_arg "")
    if(MSS_GNU_MAKE)
        set(mss_make_arg -DMAKE=${MSS_GNU_MAKE})
    endif()
    add_test(NAME source_list COMMAND ${CMAKE_COMMAND} -DROOT=${CMAKE_CURRENT_SOURCE_DIR}
             -DWORK=${CMAKE_CURRENT_BINARY_DIR} ${mss_make_arg} -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/check_sources.cmake)
endif()

if(MSS_BUILD_TOOLS)
    add_executable(mss2wav tools/mss2wav.c)
    target_link_libraries(mss2wav PRIVATE mss)
    add_executable(mss_bench tools/mss_bench.c)
    target_link_libraries(mss_bench PRIVATE mss)
endif()

if(MSS_INSTALL)
    include(GNUInstallDirs)
    include(CMakePackageConfigHelpers)
    install(TARGETS mss EXPORT mssTargets
            ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
            LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR})
    install(FILES include/mss/mss.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/mss)
    install(EXPORT mssTargets NAMESPACE mss:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/mss)
    file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/mssConfig.cmake
         "include(\"\${CMAKE_CURRENT_LIST_DIR}/mssTargets.cmake\")\n")
    write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/mssConfigVersion.cmake
        VERSION ${micro-smaf-synth_VERSION} COMPATIBILITY SameMinorVersion)
    install(FILES ${CMAKE_CURRENT_BINARY_DIR}/mssConfig.cmake ${CMAKE_CURRENT_BINARY_DIR}/mssConfigVersion.cmake
            DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/mss)
endif()
