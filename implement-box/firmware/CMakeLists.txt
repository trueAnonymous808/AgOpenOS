# The box on its board, with ESP-IDF 5.4: idf.py set-target esp32s3 build
cmake_minimum_required(VERSION 3.16)
if(IMITATED)
  set(SDKCONFIG_DEFAULTS "sdkconfig.defaults;sdkconfig.imitated")
endif()
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
file(STRINGS ${CMAKE_CURRENT_LIST_DIR}/../src/hardware.hpp version REGEX "VERSION = ")
string(REGEX MATCH "[0-9]+\\.[0-9]+\\.[0-9]+" PROJECT_VER "${version}")
project(implement-box)
