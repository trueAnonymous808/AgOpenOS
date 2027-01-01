cmake_minimum_required(VERSION 3.28)
project(implement-box LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CAN_DRIVER "VirtualCAN;SocketCAN" CACHE STRING "CAN drivers of AgIsoStack++")

# What every implement has to do on the bus: https://github.com/gunicsba/AgIsoImplementBase (MIT), on AgIsoStack++ (MIT)
include(FetchContent)
FetchContent_Declare(base GIT_REPOSITORY https://github.com/gunicsba/AgIsoImplementBase.git GIT_TAG 47e87c52314e4cb018d96fc6c0decfac5e9e33ce EXCLUDE_FROM_ALL)
# The two protocols over the network, from the gateway of https://github.com/chriskinal/SharpIsoTerm (MIT)
FetchContent_Declare(gateway GIT_REPOSITORY https://github.com/chriskinal/SharpIsoTerm.git GIT_TAG b03fc43b5d951a02af601367b71b95611e99ace7 SOURCE_SUBDIR no-cmake-here)
FetchContent_MakeAvailable(base gateway)
find_package(Python3 REQUIRED COMPONENTS Interpreter)

set(PAGES ${CMAKE_CURRENT_BINARY_DIR}/pages)
file(MAKE_DIRECTORY ${PAGES})
add_custom_command(
  OUTPUT ${PAGES}/pages.hpp
  COMMAND ${Python3_EXECUTABLE} -B ${CMAKE_CURRENT_SOURCE_DIR}/pages/make_pages.py ${base_SOURCE_DIR}/template/tools ${PAGES}/pages.hpp ${PAGES}
  DEPENDS pages/make_pages.py pages/texts.json src/settings.def)

add_library(gateway STATIC ${gateway_SOURCE_DIR}/gateway/linux/aow_link.cpp ${gateway_SOURCE_DIR}/gateway/linux/proemion_link.cpp)
target_include_directories(gateway PUBLIC ${gateway_SOURCE_DIR}/gateway/linux)

add_library(box STATIC src/box.cpp src/crossing.cpp src/dose.cpp src/grains.cpp src/guests.cpp src/helper.cpp src/new_network.cpp src/panels.cpp src/settings.cpp src/shaft.cpp src/turning.cpp src/valves.cpp src/wire.cpp ${PAGES}/pages.hpp)
target_include_directories(box PUBLIC src ${PAGES})
target_link_libraries(box PUBLIC AgIsoImplementBase gateway)
target_compile_options(box PRIVATE -Wall -Wextra -fno-rtti) # as a board builds it

# One file that runs on any Linux
add_executable(implement-box src/main_linux.cpp)
target_link_libraries(implement-box PRIVATE box)
target_link_options(implement-box PRIVATE -static -s)

enable_testing()
add_executable(parts_tests tests/parts_tests.cpp src/panels.cpp src/settings.cpp src/switches.cpp src/valves.cpp)
target_include_directories(parts_tests PRIVATE src)
add_test(NAME box_parts COMMAND parts_tests)
add_executable(dose_tests tests/dose_tests.cpp src/dose.cpp src/settings.cpp src/turning.cpp)
target_include_directories(dose_tests PRIVATE src)
add_test(NAME box_dose COMMAND dose_tests)
add_executable(grains_tests tests/grains_tests.cpp src/dose.cpp src/grains.cpp src/settings.cpp src/shaft.cpp src/turning.cpp)
target_include_directories(grains_tests PRIVATE src)
add_test(NAME box_grains COMMAND grains_tests)
add_executable(crossing_tests tests/crossing_tests.cpp)
target_link_libraries(crossing_tests PRIVATE box)
add_test(NAME box_crossing COMMAND crossing_tests)
add_executable(box_tests tests/box_tests.cpp)
target_link_libraries(box_tests PRIVATE box)
add_test(NAME box_whole COMMAND box_tests)
