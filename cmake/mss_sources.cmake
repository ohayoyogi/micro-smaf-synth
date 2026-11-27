# SPDX-License-Identifier: MIT
# Reads the library source list (MSS_SOURCE_NAMES) from mss.mk at the repository root.
#   mss_read_source_names(<root> <out_var>)
function(mss_read_source_names root out_var)
    file(STRINGS "${root}/mss.mk" line REGEX "^MSS_SOURCE_NAMES[ \t]*:=")
    list(LENGTH line n)
    if(NOT n EQUAL 1)
        message(FATAL_ERROR "mss.mk: expected one MSS_SOURCE_NAMES line, found ${n}")
    endif()
    string(REGEX REPLACE "^MSS_SOURCE_NAMES[ \t]*:=[ \t]*" "" line "${line}")
    string(STRIP "${line}" line)
    separate_arguments(names UNIX_COMMAND "${line}")
    set(${out_var} ${names} PARENT_SCOPE)
endfunction()
