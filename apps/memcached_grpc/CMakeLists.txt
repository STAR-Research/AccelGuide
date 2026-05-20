cmake_minimum_required(VERSION 3.10)
#PREPEND(PREP_SOURCES ${ROOT_DIR} ${SOURCES})
project(memcached-grpc)
include(../common.cmake)


# Generate RPC stubs
#SET(KVS_IDL_FILENAME ${CMAKE_CURRENT_SOURCE_DIR}/../kvs_client/kvs.dproto)
#execute_process(COMMAND python3 rpc_gen.py ${KVS_IDL_FILENAME} ${CMAKE_CURRENT_BINARY_DIR}
#                WORKING_DIRECTORY ${RPC_CODEGEN_PATH}
#                RESULT_VARIABLE STUB_CODEGEN_RESULT)

set(KVS_CLIENT_GRPC_BUILD_DIR "${CMAKE_CURRENT_BINARY_DIR}/../kvs_client_grpc")
if(NOT EXISTS "${KVS_CLIENT_GRPC_BUILD_DIR}/libkvs_grpc_proto.a")
    set(KVS_CLIENT_GRPC_BUILD_DIR "${CMAKE_CURRENT_BINARY_DIR}/../../kvs_client_grpc/build")
endif()

include_directories(${CMAKE_CURRENT_BINARY_DIR} ${KVS_CLIENT_GRPC_BUILD_DIR})
link_directories(${CMAKE_CURRENT_BINARY_DIR} ${KVS_CLIENT_GRPC_BUILD_DIR})
message("memcached-grpc binary dir: ${CMAKE_CURRENT_BINARY_DIR}")
message("kvs_client_grpc binary dir: ${KVS_CLIENT_GRPC_BUILD_DIR}")

FIND_PACKAGE(Boost)
IF (Boost_FOUND)
    INCLUDE_DIRECTORIES(${Boost_INCLUDE_DIR})
    ADD_DEFINITIONS( "-DHAS_BOOST" )
ENDIF()


add_library(memcached-grpc SHARED ${PREP_SOURCES} cpp/memcached_cpp_wrapper_async.cc)
target_compile_definitions(memcached-grpc PRIVATE PROFILE_LATENCY=1)
target_link_libraries(memcached-grpc
        kvs_grpc_proto
        ${_REFLECTION}
	${_GRPC_GRPCPP}
	${_PROTOBUF_LIBPROTOBUF}
         ${LIBRARIES} 
        -lboost_iostreams -lz -shared
)
include_directories(${CMAKE_CURRENT_BINARY_DIR})


# Build memcached server
SET(MEMCACHED_MAKE_CMD CPPFLAGS="-I${CMAKE_CURRENT_SOURCE_DIR}/cpp"
	                   CPPFLAGS+="-I${CMAKE_CURRENT_BINARY_DIR}"
                           CPPFLAGS+="-I${CMAKE_CURRENT_SOURCE_DIR}/../../src"
	                   LDFLAGS="-L${CMAKE_CURRENT_BINARY_DIR}"
	                   LDFLAGS+="-L${KVS_CLIENT_GRPC_BUILD_DIR}"
	                   LIBS="-lmemcached-grpc"
	                   LIBS+="-lhugetlbfs"
	                   LIBS+="-levent"
	                   LIBS+="-pthread"
                           LIBS+="-lkvs_grpc_proto")

execute_process(COMMAND autoreconf -f -i
                WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/memcached
                RESULT_VARIABLE MEMCACHED_CONFIGURE_RESULT)
if(NOT MEMCACHED_CONFIGURE_RESULT EQUAL "0")
        message(FATAL_ERROR "failed to configure memcached")
endif()

execute_process(COMMAND ./configure
                WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/memcached
                RESULT_VARIABLE MEMCACHED_CONFIGURE_RESULT)
if(NOT MEMCACHED_CONFIGURE_RESULT EQUAL "0")
        message(FATAL_ERROR "failed to configure memcached")
endif()

add_custom_target(memcached_server_grpc ALL
                  /usr/bin/make -f "${CMAKE_CURRENT_SOURCE_DIR}/memcached/Makefile" ${MEMCACHED_MAKE_CMD}
                  WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/memcached)

add_dependencies(memcached_server_grpc memcached-grpc)
