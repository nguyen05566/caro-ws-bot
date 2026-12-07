cmake_minimum_required(VERSION 3.18)
project(gomoku LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Rapfi source tree (cloned by CI in the repo root, next to native-engine/)
set(RAPFI "${CMAKE_SOURCE_DIR}/../rapfi/Rapfi")

file(GLOB RAPFI_SOURCES CONFIGURE_DEPENDS
    "${RAPFI}/command/*.cpp"
    "${RAPFI}/core/*.cpp"
    "${RAPFI}/database/*.cpp"
    "${RAPFI}/eval/*.cpp"
    "${RAPFI}/game/*.cpp"
    "${RAPFI}/search/*.cpp"
    "${RAPFI}/search/ab/*.cpp"
    "${RAPFI}/search/mcts/*.cpp"
    "${RAPFI}/config.cpp"
    "${RAPFI}/internalConfig.cpp"
)
# protocol/tuning modules are not needed in the library
list(FILTER RAPFI_SOURCES EXCLUDE REGEX ".*/main\\.cpp$")
list(FILTER RAPFI_SOURCES EXCLUDE REGEX ".*/eval/onnxevaluator\\.cpp$")
list(FILTER RAPFI_SOURCES EXCLUDE REGEX ".*/command/(database|dataprep|opengen|selfplay|tuning)\\.cpp$")
list(FILTER RAPFI_SOURCES EXCLUDE REGEX ".*/database/(dbclient|dbconfig)\\.cpp$")
list(FILTER RAPFI_SOURCES EXCLUDE REGEX ".*/command/gomocup\\.cpp$")

add_library(gomoku SHARED
    ${RAPFI_SOURCES}
    gomoku_jni.cpp
    "${RAPFI}/external/lz4/src/lz4_all.c"
    "${RAPFI}/external/lz4/src/xxhash.c"
)

target_include_directories(gomoku PRIVATE
    "${RAPFI}"
    "${RAPFI}/external"
    "${RAPFI}/external/cpptoml/include"
    "${RAPFI}/external/cxxopts/include"
    "${RAPFI}/external/lz4/include"
    "${RAPFI}/external/simde/include"
    "${RAPFI}/external/thread-pool/include"
)

target_compile_definitions(gomoku PRIVATE
    MULTI_THREADING
    USE_NEON
    NOMINMAX
)

target_compile_options(gomoku PRIVATE
    -O3
    -fvisibility=hidden
)

# JNI entry points must stay exported
target_link_options(gomoku PRIVATE -Wl,--exclude-libs,ALL)
target_link_libraries(gomoku PRIVATE log)
