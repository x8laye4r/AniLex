cmake_minimum_required(VERSION 3.20)
project(AniLex VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# Qt Automatic-Tools
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC OFF)
set(CMAKE_AUTOUIC OFF)

option(ANILEX_BUILD_TESTS "Build unit tests" OFF)

# use ccache to make compilation faster
find_program(CCACHE_PROGRAM ccache)
if (CCACHE_PROGRAM AND NOT CMAKE_CXX_COMPILER_LAUNCHER)
    set (CMAKE_CXX_COMPILER_LAUNCHER ${CCACHE_PROGRAM})
    if(ANILEX_USE_PCH AND CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        add_compile_options(-fpch-preprocess)
    endif()
endif()

# faster linking
if (UNIX AND NOT APPLE)
    find_program(MOLD_LINKER mold)
    find_program(LLD_LINKER ld.lld)
    if(MOLD_LINKER)
        add_link_options(-fuse-ld=mold)
    elseif(LLD_LINKER)
        add_link_options(-fuse-ld=lld)
    endif()

    add_compile_options($<$<CONFIG:Debug>:-gsplit-dwarf>)
endif()

set(QT_REQUIREMENTS Core Gui Widgets Network LinguistTools)
if(ANILEX_BUILD_TESTS)
    list(APPEND QT_REQUIREMENTS Test)
endif()

# only include stuff actually needed
find_package(Qt6 6.10 REQUIRED COMPONENTS ${QT_REQUIREMENTS})


# Fetch qtkeychain and link them statically
include(FetchContent)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(BUILD_TEST_APPLICATION OFF CACHE BOOL "" FORCE)
set(BUILD_TRANSLATIONS OFF CACHE BOOL "" FORCE)
set(BUILD_WITH_QT5 OFF CACHE BOOL "" FORCE)

FetchContent_Declare(
    qtkeychain
    GIT_REPOSITORY https://github.com/frankosterfeld/qtkeychain.git
    GIT_TAG        0.18.0
    GIT_SHALLOW    TRUE
)
FetchContent_MakeAvailable(qtkeychain)

if(NOT TARGET Qt6Keychain::Qt6Keychain)
    add_library(Qt6Keychain::Qt6Keychain ALIAS qt6keychain)
endif()


qt_standard_project_setup()

# compiler warnings, applied per target
function(anilex_set_options target)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive-)
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wshadow -Wconversion)
    endif()
    add_compile_definitions(${target}
        QT_DISABLE_DEPRECATED_UP_TO=0x060000 # https://runebook.dev/en/docs/qt/qstring/QT_NO_CAST_FROM_ASCII
        QT_NO_CAST_FROM_ASCII # https://runebook.dev/en/docs/qt/qtdeprecationmarkers/QT_DISABLE_DEPRECATED_UP_TO
    )
endfunction()

add_subdirectory(src)
add_subdirectory(assets)

# create a Version.h header
configure_file(
        "${CMAKE_CURRENT_SOURCE_DIR}/include/Version.h.in"
        "${CMAKE_CURRENT_SOURCE_DIR}/include/Version.h"
        @ONLY
)