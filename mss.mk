# SPDX-License-Identifier: MIT
#
# GNU make fragment for building micro-smaf-synth into another project.
#
#   MSS_DIR := path/to/micro-smaf-synth   # optional; defaults to the directory of this file
#   include $(MSS_DIR)/mss.mk
#
# Defines MSS_SOURCES (absolute paths of the library sources), MSS_INCLUDE_DIR (add it with -I)
# and MSS_CFLAGS (flags the sources need). CMakeLists.txt reads MSS_SOURCE_NAMES from this file,
# so this line is the one list of library sources.

MSS_DIR ?= $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))

MSS_SOURCE_NAMES := mss.c engine.c smf.c smaf.c tone.c tables.c drum.c profile_default.c gm_bank.c voice.c embedded.c pcm.c profile.c

MSS_SOURCES := $(addprefix $(abspath $(MSS_DIR))/src/,$(MSS_SOURCE_NAMES))
MSS_INCLUDE_DIR := $(abspath $(MSS_DIR))/include
MSS_CFLAGS := -std=c11
