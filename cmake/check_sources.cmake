# SPDX-License-Identifier: MIT
# CTest script: the source list in mss.mk (which CMakeLists.txt also reads) must name every src/*.c
# file and nothing else. With MAKE set, GNU make must expand MSS_SOURCES and MSS_INCLUDE_DIR to
# the same files.
#   cmake -DROOT=<repo> -DWORK=<scratch dir> [-DMAKE=<make>] -P check_sources.cmake
include("${CMAKE_CURRENT_LIST_DIR}/mss_sources.cmake")

mss_read_source_names("${ROOT}" listed)
file(GLOB present RELATIVE "${ROOT}/src" "${ROOT}/src/*.c")
list(SORT listed)
list(SORT present)
if(NOT listed STREQUAL present)
    message(FATAL_ERROR "mss.mk lists [${listed}] but src/ has [${present}]")
endif()

if(MAKE)
    get_filename_component(root "${ROOT}" ABSOLUTE)
    file(WRITE "${WORK}/check.mk"
         "MSS_DIR := ${root}\ninclude ${root}/mss.mk\nall:\n\t@echo $(MSS_SOURCES)\n\t@echo $(MSS_INCLUDE_DIR)\n\t@echo $(MSS_CFLAGS)\n")
    execute_process(COMMAND "${MAKE}" -s -f "${WORK}/check.mk" all
                    OUTPUT_VARIABLE out RESULT_VARIABLE rc)
    if(NOT rc EQUAL 0)
        message(FATAL_ERROR "make failed on mss.mk (${rc})")
    endif()
    string(REGEX REPLACE "\n$" "" out "${out}")
    string(REPLACE "\n" ";" lines "${out}")
    list(GET lines 0 srcs)
    list(GET lines 1 inc)
    list(GET lines 2 cflags)
    separate_arguments(srcs UNIX_COMMAND "${srcs}")
    set(want "")
    foreach(f IN LISTS present)
        list(APPEND want "${root}/src/${f}")
    endforeach()
    list(SORT srcs)
    if(NOT srcs STREQUAL want)
        message(FATAL_ERROR "MSS_SOURCES from make is [${srcs}], expected [${want}]")
    endif()
    if(NOT inc STREQUAL "${root}/include" OR NOT EXISTS "${inc}/mss/mss.h")
        message(FATAL_ERROR "MSS_INCLUDE_DIR from make is ${inc}")
    endif()
    if(NOT cflags STREQUAL "-std=c11")
        message(FATAL_ERROR "MSS_CFLAGS from make is ${cflags}")
    endif()
endif()
