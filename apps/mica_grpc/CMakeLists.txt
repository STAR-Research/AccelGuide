cmake_minimum_required(VERSION 3.10)
project(mica_grpc)
include(../common.cmake)

# Generate RPC stubs
FIND_PACKAGE(Boost)
IF (Boost_FOUND)
    INCLUDE_DIRECTORIES(${Boost_INCLUDE_DIR})
    ADD_DEFINITIONS( "-DHAS_BOOST" )
ENDIF()
include_directories(${CMAKE_CURRENT_BINARY_DIR})
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/mica)
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/cpp)
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/../kvs_client_grpc/build)



add_definitions(-pthread)
add_definitions(-g -Wall -Wextra -Wsign-conversion -Winline -Wno-unused-function)
add_definitions(-Wconversion)
add_definitions(-O9)
add_definitions(-msse4.2 -march=corei7)

link_directories(${CMAKE_CURRENT_BINARY_DIR})
link_directories(${CMAKE_CURRENT_BINARY_DIR}/../..)

# Build mica server
# common source files
set(MICA_SOURCES ${MICA_SOURCES} ${CMAKE_CURRENT_SOURCE_DIR}/mica/hash.c)
#set(MICA_SOURCES ${MICA_SOURCES} ${CMAKE_CURRENT_SOURCE_DIR}/mica/city.c)
set(MICA_SOURCES ${MICA_SOURCES} ${CMAKE_CURRENT_SOURCE_DIR}/mica/shm.c)
set(MICA_SOURCES ${MICA_SOURCES} ${CMAKE_CURRENT_SOURCE_DIR}/cpp/memcached_cpp_wrapper_async.cc)

# common libraries
set(LIBRARIES ${LIBRARIES} rt m pthread)

# mica server
include_directories(${CMAKE_CURRENT_BINARY_DIR} ${CMAKE_CURRENT_BINARY_DIR}/../kvs_client_grpc ${CMAKE_CURRENT_SOURCE_DIR}/../kvs_client_grpc/build)
link_directories(${CMAKE_CURRENT_BINARY_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../kvs_client_grpc/build)
add_executable(mica_server mica_server.cc ${MICA_SOURCES})
target_compile_definitions(mica_server PRIVATE NO_MD4=1)
message("reflection: ${_REFLECTION}")
message("grpc: ${_GRPC_GRPCPP}")
message("proto: ${_PROTOBUF_LIBPROTOBUF}")
message("reflection: ${_REFLECTION}")

target_link_libraries(mica_server ${LIBRARIES} -lboost_iostreams
kvs_grpc_proto
${_REFLECTION}
${_GRPC_GRPCPP}
${_PROTOBUF_LIBPROTOBUF}
-pthread
)
