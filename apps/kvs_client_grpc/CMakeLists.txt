cmake_minimum_required(VERSION 3.8)
project(kvs_client_grpc)
include(../common.cmake)

# SET(KVS_IDL_FILENAME ${CMAKE_CURRENT_SOURCE_DIR}/kvs.dproto)
# execute_process(COMMAND python3 rpc_gen.py ${KVS_IDL_FILENAME} ${CMAKE_CURRENT_BINARY_DIR}
#                 WORKING_DIRECTORY ${RPC_CODEGEN_PATH}
#                 RESULT_VARIABLE STUB_CODEGEN_RESULT)
# if(NOT STUB_CODEGEN_RESULT EQUAL "0")
#         message(FATAL_ERROR "failed to generate RPC stubs")
# endif()

# Proto file
get_filename_component(kvs_proto "./kvs.proto" ABSOLUTE)
get_filename_component(kvs_proto_path "${kvs_proto}" PATH)


# Generate RPC stubs
set(kvs_proto_srcs "${CMAKE_CURRENT_BINARY_DIR}/kvs.pb.cc")
set(kvs_proto_hdrs "${CMAKE_CURRENT_BINARY_DIR}/kvs.pb.h")
set(kvs_grpc_srcs "${CMAKE_CURRENT_BINARY_DIR}/kvs.grpc.pb.cc")
set(kvs_grpc_hdrs "${CMAKE_CURRENT_BINARY_DIR}/kvs.grpc.pb.h")
add_custom_command(
      OUTPUT "${kvs_proto_srcs}" "${kvs_proto_hdrs}" "${kvs_grpc_srcs}" "${kvs_grpc_hdrs}"
      COMMAND ${_PROTOBUF_PROTOC}
      ARGS --grpc_out "${CMAKE_CURRENT_BINARY_DIR}"
        --cpp_out "${CMAKE_CURRENT_BINARY_DIR}"
        -I "${kvs_proto_path}"
        --plugin=protoc-gen-grpc="${_GRPC_CPP_PLUGIN_EXECUTABLE}"
        "${kvs_proto}"
      DEPENDS "${kvs_proto}")
include_directories(${CMAKE_CURRENT_BINARY_DIR})
include_directories(${CMAKE_CURRENT_SOURCE_DIR})
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/../mica_grpc/mica)


link_directories(${CMAKE_CURRENT_BINARY_DIR}/../..)

add_library(kvs_grpc_proto
	${kvs_grpc_srcs}
	${kvs_grpc_hdrs}
	${kvs_proto_srcs}
	${kvs_proto_hdrs})
set_target_properties(kvs_grpc_proto PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_link_libraries(kvs_grpc_proto PUBLIC
	${_REFLECTION}
	${_GRPC_GRPCPP}
	${_PROTOBUF_LIBPROTOBUF})


FIND_PACKAGE(Boost)
IF (Boost_FOUND)
    INCLUDE_DIRECTORIES(${Boost_INCLUDE_DIR})
    ADD_DEFINITIONS( "-DHAS_BOOST" )
ENDIF()


# Build kvs client
set(KVS_CLIENT_SRC kvs_client.cc benchmark.cc ${CMAKE_CURRENT_SOURCE_DIR}/../mica_grpc/mica/shm.c)
add_executable(grpc_kvs_client ${KVS_CLIENT_SRC})
target_link_libraries(grpc_kvs_client 
	kvs_grpc_proto
	${_REFLECTION}
	${_GRPC_GRPCPP}
	${_PROTOBUF_LIBPROTOBUF}
	-pthread
	-lboost_iostreams
	)
