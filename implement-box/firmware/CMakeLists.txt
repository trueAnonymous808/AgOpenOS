# The box on its board, with ESP-IDF 5.4: idf.py set-target esp32s3 build
cmake_minimum_required(VERSION 3.16)
if(IMITATED)
  set(SDKCONFIG_DEFAULTS "sdkconfig.defaults;sdkconfig.imitated")
endif()
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(implement-box VERSION 0.2.0)
