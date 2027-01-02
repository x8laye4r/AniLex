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
option(ANILEX_USE_PCH "Create precompiled header" ON)
option(ANILEX_FLATPAK_BUILD "Build a flatpak" OFF)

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

set(QT_REQUIREMENTS Core Gui Widgets Network LinguistTools HttpServer)
if(ANILEX_BUILD_TESTS)
    list(APPEND QT_REQUIREMENTS Test)
endif()

# only include stuff actually needed
find_package(Qt6 6.8 REQUIRED COMPONENTS ${QT_REQUIREMENTS})

if(ANILEX_FLATPAK_BUILD)
    find_package(Qt6Keychain REQUIRED)
else()
    include(FetchContent)
    set(BUILD_SHARED_LIBS OFF)
    set(BUILD_TEST_APPLICATION OFF)
    set(BUILD_TRANSLATIONS OFF)
    set(BUILD_WITH_QT5 OFF)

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
endif()

qt_standard_project_setup()

# build python codegen with cmake
if(NOT ANILEX_FLATPAK_BUILD AND NOT DEFINED Python3_EXECUTABLE)
    foreach(_py bin/python3 Scripts/python.exe)
        if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/codegen/.venv/${_py}")
            set(Python3_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/codegen/.venv/${_py}")
        endif()
    endforeach()
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter)

# test if graphql is available
execute_process(COMMAND "${Python3_EXECUTABLE}" -c "import graphql"
        RESULT_VARIABLE _rc OUTPUT_QUIET ERROR_QUIET)
if(NOT _rc EQUAL 0)
    message(FATAL_ERROR "'${Python3_EXECUTABLE}' lacks graphql-core. "
            "Install codegen/requirements.txt or pass -DPython3_EXECUTABLE=...")
endif()

set(ANILEX_GENERATED_DIR "${CMAKE_CURRENT_BINARY_DIR}/include/generated")
# these files won't change much so I guess GLOB is fine here
file(GLOB_RECURSE _codegen_inputs CONFIGURE_DEPENDS
        "${CMAKE_CURRENT_SOURCE_DIR}/codegen/main.py"
        "${CMAKE_CURRENT_SOURCE_DIR}/src/api/*.graphql")
file(GLOB _codegen_scripts CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/codegen/*.py")

# put global path
set(_outputs GraphQL.h GraphQLCommon.h GraphQLEnums.h GraphQLFragments.h GraphQLInputs.h)
list(TRANSFORM _outputs PREPEND "${ANILEX_GENERATED_DIR}/")

add_custom_command(
        OUTPUT ${_outputs}
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/codegen/main.py"
        --output "${ANILEX_GENERATED_DIR}"
        DEPENDS ${_codegen_scripts} ${_codegen_inputs}
        COMMENT "Generating GraphQL C++ headers"
        VERBATIM)
add_custom_target(anilex_codegen DEPENDS ${_outputs})

# compiler warnings, applied per target
function(anilex_set_options target)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive-)
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wshadow -Wconversion)
    endif()
    target_compile_definitions(${target} PRIVATE
        QT_DISABLE_DEPRECATED_UP_TO=0x060000 # https://runebook.dev/en/docs/qt/qtdeprecationmarkers/QT_DISABLE_DEPRECATED_UP_TO
        QT_NO_CAST_FROM_ASCII # https://runebook.dev/en/docs/qt/qstring/QT_NO_CAST_FROM_ASCII
    )
endfunction()

add_subdirectory(src)
add_subdirectory(assets)

# create a Version.h header
configure_file(
        "${CMAKE_CURRENT_SOURCE_DIR}/include/Version.h.in"
        "${CMAKE_CURRENT_BINARY_DIR}/include/Version.h"
        @ONLY
)