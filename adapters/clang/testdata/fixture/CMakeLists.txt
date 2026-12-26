# The build of the invented lending library. The adapter reads only the
# project's name here; it never runs CMake. compile_commands.json holds what
# CMake would write, with paths relative to this folder.
cmake_minimum_required(VERSION 3.20)
project(lending VERSION 1.0 LANGUAGES CXX)

add_library(lending src/book.cc src/catalogue.cc src/library.cc src/store/memory_store.cc)
target_include_directories(lending PUBLIC include)
target_compile_definitions(lending PUBLIC LENDING_WITH_AUDIT=1)
add_executable(lendctl app/lendctl.cc)
target_link_libraries(lendctl lending)
add_executable(report tools/report/main.cc)
target_link_libraries(report lending)
