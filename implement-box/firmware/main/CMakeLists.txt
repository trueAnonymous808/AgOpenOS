set(BOX ${CMAKE_CURRENT_LIST_DIR}/../..)
if(IMITATED)      # idf.py -D IMITATED=1: for the trials
  set(HANGS_ON_IT imitated.cpp)
else()
  set(HANGS_ON_IT board.cpp bought.cpp own.cpp ${BOX}/src/switches.cpp)
endif()
idf_component_register(
  SRCS app_main.cpp network.cpp ${HANGS_ON_IT} ${BOX}/src/box.cpp ${BOX}/src/crossing.cpp ${BOX}/src/dose.cpp ${BOX}/src/grains.cpp ${BOX}/src/guests.cpp ${BOX}/src/helper.cpp ${BOX}/src/new_network.cpp ${BOX}/src/panels.cpp
       ${BOX}/src/settings.cpp ${BOX}/src/shaft.cpp ${BOX}/src/turning.cpp ${BOX}/src/valves.cpp ${BOX}/src/wire.cpp
  INCLUDE_DIRS . ${BOX}/src
  PRIV_REQUIRES driver esp_adc esp_driver_gpio esp_driver_i2c esp_driver_spi esp_driver_uart esp_eth esp_event esp_hw_support esp_netif esp_rom esp_timer lwip nvs_flash pthread)

# The same libraries as in ../../CMakeLists.txt. Of the base only the sources: its own CMake is for a computer
set(CAN_DRIVER "TWAI" CACHE STRING "CAN drivers of AgIsoStack++" FORCE)
include(FetchContent)
FetchContent_Declare(base GIT_REPOSITORY https://github.com/gunicsba/AgIsoImplementBase.git GIT_TAG 47e87c52314e4cb018d96fc6c0decfac5e9e33ce SOURCE_SUBDIR no-cmake-here)
FetchContent_Declare(AgIsoStack GIT_REPOSITORY https://github.com/Open-Agriculture/AgIsoStack-plus-plus.git GIT_TAG 7518c62923f8c50c0eab045ce35b8e454d04ac15)
FetchContent_Declare(gateway GIT_REPOSITORY https://github.com/chriskinal/SharpIsoTerm.git GIT_TAG b03fc43b5d951a02af601367b71b95611e99ace7 SOURCE_SUBDIR no-cmake-here)
FetchContent_MakeAvailable(base AgIsoStack gateway)
target_sources(${COMPONENT_LIB} PRIVATE ${base_SOURCE_DIR}/src/implement_runtime.cpp ${base_SOURCE_DIR}/src/device_description.cpp
  ${gateway_SOURCE_DIR}/gateway/linux/aow_link.cpp ${gateway_SOURCE_DIR}/gateway/linux/proemion_link.cpp)
target_include_directories(${COMPONENT_LIB} PRIVATE ${base_SOURCE_DIR}/include ${gateway_SOURCE_DIR}/gateway/linux)
target_link_libraries(${COMPONENT_LIB} PRIVATE Isobus HardwareIntegration Utility)

idf_build_get_property(python PYTHON)
set(PAGES ${CMAKE_CURRENT_BINARY_DIR}/pages)
file(MAKE_DIRECTORY ${PAGES})
add_custom_command(
  OUTPUT ${PAGES}/pages.hpp
  COMMAND ${python} -B ${BOX}/pages/make_pages.py ${base_SOURCE_DIR}/template/tools ${PAGES}/pages.hpp
  DEPENDS ${BOX}/pages/make_pages.py ${BOX}/pages/texts.json ${BOX}/src/settings.def)
add_custom_target(pages DEPENDS ${PAGES}/pages.hpp)
add_dependencies(${COMPONENT_LIB} pages)
target_include_directories(${COMPONENT_LIB} PRIVATE ${PAGES})
