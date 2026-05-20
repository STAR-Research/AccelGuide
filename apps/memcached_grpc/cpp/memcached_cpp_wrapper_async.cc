#include "memcached_cpp_wrapper.h"

//#include "rpc_server_callback.h"
//#include "rpc_threaded_server.h"

#include <memory>
#include <iomanip>
#include <iostream>
#include <vector>
#include <thread>

#include <memory>
#include <string>

#include <grpcpp/ext/proto_server_reflection_plugin.h>
#include <grpcpp/grpcpp.h>
#include <grpcpp/health_check_service_interface.h>

#include <fstream>
#include <iostream>
#include <boost/iostreams/filtering_streambuf.hpp>
#include <boost/iostreams/copy.hpp>
#include <boost/iostreams/filter/gzip.hpp>
#include <sstream>
#define _GNU_SOURCE 
#include <sched.h>

#include "kvs.grpc.pb.h"


using grpc::Channel;
using grpc::ClientAsyncResponseReader;
using grpc::ClientContext;
using grpc::CompletionQueue;
using grpc::Status;
using kvs_rpc::KeyValueStore;

using grpc::Server;
using grpc::ServerAsyncResponseWriter;
using grpc::ServerBuilder;
using grpc::ServerCompletionQueue;
using grpc::ServerContext;
using grpc::Status;

using grpc::CallbackServerContext;
using grpc::Server;
using grpc::ServerBuilder;
using grpc::ServerUnaryReactor;
using grpc::Status;

#define COMPRESSED true

static uint64_t rdtsc() {
  unsigned int lo, hi;
  __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
  return ((uint64_t)hi << 32) | lo;
}


// Logic and data behind the server's behavior.
class ServerImpl final {
 public:
  ~ServerImpl() {
    server_->Shutdown();
    // Always shutdown the completion queue after the server.
    cq_->Shutdown();
  }
   int (*set_callback)(struct CallHandler,
                            struct SetRequest_,
                            struct SetResponse_*);
   int (*get_callback)(struct CallHandler,
                            struct GetRequest_,
                            struct GetResponse_*);
   int (*populate_callback)(struct CallHandler,
                            struct PopulateRequest_,
                            struct PopulateResponse_*);


  void set_callbacks(int (*set)(struct CallHandler,
                                    struct SetRequest_,
                                    struct SetResponse_*),
                        int (*get)(struct CallHandler,
                                    struct GetRequest_,
                                    struct GetResponse_*),
                        int (*populate)(struct CallHandler,
                                        struct PopulateRequest_,
                                        struct PopulateResponse_*)) {
    set_callback = set;
    get_callback = get;
    populate_callback = populate;
  }
  static uint8_t argv[256];
  static uint16_t argl;
  // There is no shutdown handling in this code.
  void Run(uint16_t port) {
    // std::string server_address = absl::StrFormat("0.0.0.0:%d", port);
    std::string server_address("unix-abstract:grpc%00abstract");
    // uint8_t ServerImpl::argv = {};
    struct SetRequest_ args;
    char key[6] = "keyyy";
    char value[6] = "value";
    memcpy(args.key, key, 6);
    memcpy(args.value, value, 6);
    // args.key = "keyyy";
    // args.value = "value";
    args.timestamp = rdtsc();
    std::stringstream args_stream;
    for (int i = 0; i < sizeof(SetRequest_); i++) {
        args_stream << reinterpret_cast<char*>(const_cast<SetRequest_*>(&args))[i];
        //std::cout << std::bitset<8>((int)(reinterpret_cast<char*>(const_cast<GetRequest_*>(&args))[i])) << " ";
    }

#if COMPRESSED
    std::stringstream compressed;
    boost::iostreams::filtering_streambuf<boost::iostreams::output> out;
    out.push(boost::iostreams::gzip_compressor());
    out.push(compressed);
    boost::iostreams::copy(args_stream, out);
    std::string out_str = compressed.str();

    size_t copy_size = std::min(sizeof(argv), out_str.size());
    memset(argv, 0, sizeof(argv));
    memcpy(argv, out_str.data(), copy_size);
    argl = copy_size;
    if (out_str.size() > copy_size) {
      std::cerr << "WARNING: compressed request truncated from " << out_str.size() << " to " << copy_size << " bytes\n";
    }
#else
    std::string raw = args_stream.str();
    size_t copy_size = std::min(sizeof(argv), raw.size());
    memset(argv, 0, sizeof(argv));
    memcpy(argv, raw.data(), copy_size);
    argl = copy_size;
#endif
    //memcpy(request.argv, reinterpret_cast<const void*>(&args), sizeof(GetRequest));
    //request.argv[0] = 0b000000000;
    ServerBuilder builder;
    // Listen on the given address without any authentication mechanism.
    builder.AddListeningPort(server_address, grpc::InsecureServerCredentials());
    builder.SetDefaultCompressionAlgorithm(GRPC_COMPRESS_GZIP);
    // Register "service_" as the instance through which we'll communicate with
    // clients. In this case it corresponds to an *asynchronous* service.
    builder.RegisterService(&service_);
    // Get hold of the completion queue used for the asynchronous communication
    // with the gRPC runtime.
    cq_ = builder.AddCompletionQueue();
    // Finally assemble the server.
    server_ = builder.BuildAndStart();
    std::cout << "Server listening on " << server_address << std::endl;

    // Proceed to the server's main loop.
    // std::vector<std::thread> listeners;
    // for (int i = 0; i < 5; i++) {
    //   std::thread listener(&ServerImpl::HandleRpcs, this);

    // }
    // for(int i = 0; i < 5; i++) {
    //     listeners[i].join();
    // }

    HandleRpcs();
  }
  // uint8_t ServerImpl::argv[64-12] = {};

 private:
  // Class encompassing the state and logic needed to serve a request.
  class CallData {
   public:
    int (*set_callback)(struct CallHandler,
                            struct SetRequest_,
                            struct SetResponse_*);
    int (*get_callback)(struct CallHandler,
                            struct GetRequest_,
                            struct GetResponse_*);
    int (*populate_callback)(struct CallHandler,
                            struct PopulateRequest_,
                            struct PopulateResponse_*);

    // Take in the "service" instance (in this case representing an asynchronous
    // server) and the completion queue "cq" used for asynchronous communication
    // with the gRPC runtime.
    CallData(KeyValueStore::AsyncService* service, ServerCompletionQueue* cq, 
                        int (*set_)(struct CallHandler,
                                    struct SetRequest_,
                                    struct SetResponse_*),
                        int (*get_)(struct CallHandler,
                                    struct GetRequest_,
                                    struct GetResponse_*),
                        int (*populate_)(struct CallHandler,
                                        struct PopulateRequest_,
                                        struct PopulateResponse_*))
        : service_(service), cq_(cq), responder_(&ctx_), status_(CREATE), set_callback(set_), get_callback(get_), populate_callback(populate_) {
      // Invoke the serving logic right away.
      Proceed();
    }

    void Proceed() {
      if (status_ == CREATE) {
        // Make this instance progress to the PROCESS state.
        status_ = PROCESS;

        // As part of the initial CREATE state, we *request* that the system
        // start processing SayHello requests. In this request, "this" acts are
        // the tag uniquely identifying the request (so that different CallData
        // instances can serve different requests concurrently), in this case
        // the memory address of thirequests CallData instance.
        service_->Requestset(&ctx_, &request, &responder_, cq_, cq_,
                                  this);
      } else if (status_ == PROCESS) {
        // Spawn a new CallData instance to serve new clients while we process
        // the one for this CallData. The instance will deallocate itself as
        // part of its FINISH state.
        uint32_t rcv_time = rdtsc();
        // std::cout << "client->server\t" << (rcv_time-request.timestamp())/4.009 << " ns" << std::endl;
        uint32_t ts = request.timestamp();
        // std::cout << "timestamp\t" << ts << "\t" << rcv_time << std::endl;
        new CallData(service_, cq_, set_callback, get_callback, populate_callback);
        // std::cout << "here\n" << std::endl;

        // The actual processing.
        struct SetRequest_ req;
        struct SetResponse_ resp;
        // std::cout << "here " << request->value() << std::endl;
        // // std::cout << compressed.str();
        // for (char ch : value.str()) {
        //     std::cout << std::hex << "0x" << static_cast<unsigned int>(static_cast<unsigned char>(ch)) << " ";
        // }
        // std::cout << std::dec;

        // std::cout << std::endl;
        // std::stringstream decomp_val;
        std::stringstream decomp_val;
        // std::cout << "here\n" << std::endl;
        uint64_t compress_start = rdtsc();

        for (int iter = 0; iter < 1; iter ++) {

        if (ServerImpl::argl > 0){
          std::stringstream value;
        // std::cout << "here\n" << std::endl;

          for (int j = 0; j < ServerImpl::argl; j++ ) {
            // std::cout << std::hex << static_cast<unsigned int>(static_cast<unsigned char>()) << " ";
            value << reinterpret_cast<char *>(ServerImpl::argv)[j];
          }
        // std::cout << "here\n" << std::endl;
          // std::cout << std::dec << std::endl;
          // value << reinterpret_cast<char *>((req_pckt_1+i)->argv);
          // for (char ch : value.str() ) {
          //   std::cout << std::hex << static_cast<unsigned int>(static_cast<unsigned char>((ch))) << " ";
          //   // value << reinterpret_cast<char *>((req_pckt_1+i)->argv)[i]
          // }
          // std::cout << std::dec << std::endl;
          // std::cout << value.str() << std::endl;
          // std::string str_val( static_cast<const char *>((req_pckt_1+i)->argv));
          // value << str_val;
          // std::string str_value = value.str();
          // reverse(str_value.begin(), str_value.end());
        // std::cout << "here\n" << std::endl;

#if COMPRESSED
          boost::iostreams::filtering_streambuf<boost::iostreams::input> in;
          in.push(boost::iostreams::gzip_decompressor());
          in.push(value);
          boost::iostreams::copy(in, decomp_val);
          std::string args = decomp_val.str();
#else
          std::string args(reinterpret_cast<char*>(ServerImpl::argv), ServerImpl::argl);
          decomp_val.str(args);
#endif
          // std::cout << "here2" << std::endl;

          // memcpy(req_pckt_1+i, &args, 52);
          // std::cout << args.size() << std::endl;
          // for (int i = 0; i < args.size() && i < 52; i++) {
          //   // std::cout << std::dec << i << std::endl;
          //   (rcvd)->argv[i] = (uint8_t)args.c_str()[i];
          //   // std::cout << std::hex << static_cast<unsigned int>(static_cast<unsigned char>((args.c_str()[i]))) << " ";
          // }
        }
        }
        uint64_t compress_end = rdtsc();
        // std::cout << "compress\t" << (compress_end - compress_start)/300 << std::endl;
        // std::cout << "here3\n" << std::endl;

        // std::cout << "here3" << std::endl;

        req.timestamp = request.timestamp();
        strcpy(req.key, request.key().c_str());
        strcpy(req.value, request.value().c_str());
        // std::cout << req.key << "\t" << req.value <<  std::endl;
        struct CallHandler handler;
        uint64_t start = rdtsc();
        for(int i = 0; i < 1; i++) {
          int status = set_callback(handler, req, &resp);
        }
        uint64_t end = rdtsc();
        // std::cout << "set\t" << (end - start) << std::endl;
        // std::cout << "here3" << std::endl;

        reply.set_status(resp.status);
        reply.set_timestamp(req.timestamp);
        // ServerUnaryReactor* reactor = context->DefaultReactor();
        // reactor->Finish(Status::OK);
        // return reactor;
          // std::cout << "here4" << std::endl;

        // And we are done! Let the gRPC runtime know we've finished, using the
        // memory address of this instance as the uniquely identifying tag for
        // the event.
        status_ = FINISH;
        responder_.Finish(reply, Status::OK, this);
      } else {
        // CHECK_EQ(status_, FINISH);
        // Once in the FINISH state, deallocate ourselves (CallData).
        delete this;
      }
    }

  

   private:

    // The means of communication with the gRPC runtime for an asynchronous
    // server.
    KeyValueStore::AsyncService* service_;
    // The producer-consumer queue where for asynchronous server notifications.
    ServerCompletionQueue* cq_;
    // Context for the rpc, allowing to tweak aspects of it such as the use
    // of compression, authentication, as well as to send metadata back to the
    // client.
    ServerContext ctx_;

    // What we get from the client.
    kvs_rpc::SetRequest request;
    // What we send back to the client.
    kvs_rpc::SetResponse reply;

    // The means to get back to the client.
    ServerAsyncResponseWriter<kvs_rpc::SetResponse> responder_;

    // Let's implement a tiny state machine with the following states.
    enum CallStatus { CREATE, PROCESS, FINISH };
    CallStatus status_;  // The current serving state.
  };

  // This can be run in multiple threads if needed.
  void HandleRpcs() {
    // Spawn a new CallData instance to serve new clients.
    new CallData(&service_, cq_.get(), set_callback, get_callback, populate_callback);
    void* tag;  // uniquely identifies a request.
    bool ok;
    while (true) {
      // Block waiting to read the next event from the completion queue. The
      // event is uniquely identified by its tag, which in this case is the
      // memory address of a CallData instance.
      // The return value of Next should always be checked. This return value
      // tells us whether there is any kind of event or cq_ is shutting down.
      if(cq_->Next(&tag, &ok));
      // CHECK(ok);
      static_cast<CallData*>(tag)->Proceed();
    }
  }



  std::unique_ptr<ServerCompletionQueue> cq_;
  KeyValueStore::AsyncService service_;
  std::unique_ptr<Server> server_;

};

  uint8_t ServerImpl::argv[256] = {0};
  uint16_t ServerImpl::argl = 0;


void RunServer(uint16_t port, int (*set)(struct CallHandler,
                                                    struct SetRequest_,
                                                    struct SetResponse_*),
                            int (*get)(struct CallHandler,
                                    struct GetRequest_,
                                    struct GetResponse_*),
                            int (*populate)(struct CallHandler,
                                            struct PopulateRequest_,
                                            struct PopulateResponse_*)) {

  ServerImpl server;
  server.set_callbacks(set, get, populate);
  pthread_t self = pthread_self();
  cpu_set_t cpuset;
  CPU_ZERO(&cpuset);
  CPU_SET(7, &cpuset);
  int rc = pthread_setaffinity_np(self, sizeof(cpu_set_t), &cpuset);

  server.Run(port);

}



static std::vector<const void*> fn_ptr;


void perf_callback(const std::vector<uint64_t>& counters) {
    return;
}


int memcached_wrapper_init_and_start_server() {
    return 0;
}

int memcached_wrapper_open_connection(const char* client_ip,
                                      uint16_t client_port,
                                      uint32_t c_id) {

    return 0;
}

static std::thread* server_thread;
// static std::unique_ptr<std::thread> server_thread;

int memcached_wrapper_register_functions(int (*set)(struct CallHandler,
                                                    struct SetRequest_,
                                                    struct SetResponse_*),
                                         int (*get)(struct CallHandler,
                                                    struct GetRequest_,
                                                    struct GetResponse_*),
                                         int (*populate)(struct CallHandler,
                                                         struct PopulateRequest_,
                                                         struct PopulateResponse_*)) {
    server_thread = new std::thread(RunServer, 3138, set, get, populate);
    // server_thread = thread;
    return 0;
}

int memcached_wrapper_run_new_listening_thread(int pin_cpu) {
	pin_cpu = pin_cpu % 8;
    return 0;
}

int memcached_wrapper_set_lb(int lb) {
    return 0;
}
