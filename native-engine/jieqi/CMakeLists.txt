cmake_minimum_required(VERSION 3.18)
project(jieqi LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# JieqiCore engine sources (copied from jieqi-core-main, GPL-3.0)
set(SRC "${CMAKE_SOURCE_DIR}/src")

file(GLOB_RECURSE JIEQI_SOURCES CONFIGURE_DEPENDS
    "${SRC}/*.cpp"
)
list(FILTER JIEQI_SOURCES EXCLUDE REGEX ".*/main\\.cpp$")
list(FILTER JIEQI_SOURCES EXCLUDE REGEX ".*/benchmark\\.cpp$")

add_library(jieqi SHARED
    ${JIEQI_SOURCES}
    jieqi_jni.cpp
)

target_include_directories(jieqi PRIVATE "${SRC}")

target_compile_definitions(jieqi PRIVATE
    IS_64BIT
    USE_NEON
    NO_PREFETCH
    NOMINMAX
)

target_compile_options(jieqi PRIVATE
    -O3
    -fvisibility=hidden
    -Wno-deprecated-register
    -Wno-attributes
)

target_link_libraries(jieqi PRIVATE log)

# UCI executable for smoke testing on x86 runners via binfmt (same sources as the .so)
add_executable(jieqi-test
    ${JIEQI_SOURCES}
    "${SRC}/main.cpp"
)
target_include_directories(jieqi-test PRIVATE "${SRC}")
target_compile_definitions(jieqi-test PRIVATE IS_64BIT USE_NEON NO_PREFETCH NOMINMAX)
target_compile_options(jieqi-test PRIVATE -O3)
