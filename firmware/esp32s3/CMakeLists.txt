# ESP32-S3 firmware: MSS_APP=bench (render cost over USB serial) or MSS_APP=player (I2S output). Build with ESP-IDF 5.3:
#   docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v $PWD:/work -w /work/firmware/esp32s3 \
#       espressif/idf:release-v5.3 bash -c \
#       "idf.py set-target esp32s3 && idf.py -DMSS_APP=player -DMSS_SONGS='a.mmf;b.mid' build"
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(mss_esp32s3_bench)
