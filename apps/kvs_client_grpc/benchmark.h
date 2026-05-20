#ifndef _BENCHMARK_H_
#define _BENCHMARK_H_

#include "rpc_call.h"
// #include "rpc_client.h"
//#include "rpc_types.h"
#include <memory>
#include <string>

#include <grpc/support/log.h>
#include <grpcpp/grpcpp.h>

#include "kvs.grpc.pb.h"

#include <fstream>
#include <iostream>
#include <boost/iostreams/filtering_streambuf.hpp>
#include <boost/iostreams/copy.hpp>
#include <boost/iostreams/filter/gzip.hpp>
#include <sstream>


using grpc::Channel;
using grpc::ClientAsyncResponseReader;
using grpc::ClientContext;
using grpc::CompletionQueue;
using grpc::Status;
using kvs_rpc::KeyValueStore;

#define SET 0
#define GET 1
#define POPULATE 2
#define COMPRESSED true


static uint64_t rdtsc() {
  unsigned int lo, hi;
  __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
  return ((uint64_t)hi << 32) | lo;
}

class KvsClient {
 public:
    // static std::thread* listener;
  explicit KvsClient(std::shared_ptr<Channel> channel)
      : stub_(KeyValueStore::NewStub(channel)) {
        //   listener = new std::thread(&this->AsyncCompleteRpc());
      }

  // Assembles the client's payload and sends it to the server.
  void set(const uint64_t timestamp, const std::string& key, const std::string& value) {
    // Data we are sending to the server.

    // Data we are sending to the server.
    kvs_rpc::SetRequest request;
    request.set_timestamp(timestamp);
    request.set_key(key);
    // std::cout << "key size" << key.size() << std::endl;
    // std::cout << "timestamp\t" << timestamp << std::endl;
    std::stringstream val;
    val << value;
    std::stringstream compressed;
    uint32_t start_time= rdtsc();
    if (COMPRESSED) {
        boost::iostreams::filtering_streambuf<boost::iostreams::input> in;
        in.push(boost::iostreams::gzip_compressor());
        // out.push(boost::iostreams)
        in.push(val);
        // out.write(value.c_str());
        
        boost::iostreams::copy(in, compressed);

    } else {
        compressed << val.str();
    }

    uint32_t end_time = rdtsc();
    // std::cout << "compression time: " <<  (end_time - start_time)/4.009 << std::endl;
    // std::cout << compressed.str();
    // std::cout << compressed.str().size() << std::endl;
    // for (char ch : compressed.str()) {
    //     std::cout << std::hex << "0x" << static_cast<unsigned int>(static_cast<unsigned char>(ch)) << " " ;
    // }
    // std::cout << std::dec;
    // std::cout << "\n";
    request.set_value(compressed.str().c_str(), compressed.str().size());

    // Call object to store rpc data
    AsyncClientCall* call = new AsyncClientCall;
    call->type = SET;

    // stub_->PrepareAsyncSayHello() creates an RPC object, returning
    // an instance to store in "call" but does not actually start the RPC
    // Because we are using the asynchronous API, we need to hold on to
    // the "call" instance in order to get updates on the ongoing RPC.
    call->set_response_reader =
        stub_->PrepareAsyncset(&call->context, request, &cq_);

    // StartCall initiates the RPC call
    call->set_response_reader->StartCall();

    // Request that, upon completion of the RPC, "reply" be updated with the
    // server's response; "status" with the indication of whether the operation
    // was successful. Tag the request with the memory address of the call
    // object.
    call->set_response_reader->Finish(&call->set_reply, &call->status, (void*)call);
  }

  void get(const uint32_t timestamp, const std::string& key) {
    // Data we are sending to the server.

    // Data we are sending to the server.
    kvs_rpc::GetRequest request;
    request.set_timestamp(timestamp);
    request.set_key(key);

    // Call object to store rpc data
    AsyncClientCall* call = new AsyncClientCall;
    call->type = GET;

    // stub_->PrepareAsyncSayHello() creates an RPC object, returning
    // an instance to store in "call" but does not actually start the RPC
    // Because we are using the asynchronous API, we need to hold on to
    // the "call" instance in order to get updates on the ongoing RPC.
    call->get_response_reader =
        stub_->PrepareAsyncget(&call->context, request, &cq_);

    // StartCall initiates the RPC call
    call->get_response_reader->StartCall();

    // Request that, upon completion of the RPC, "reply" be updated with the
    // server's response; "status" with the indication of whether the operation
    // was successful. Tag the request with the memory address of the call
    // object.
    call->get_response_reader->Finish(&call->get_reply, &call->status, (void*)call);
    // uint32_t end_ts = rdtsc();
    // std::cout << timestamp <<  "\t" << end_ts << "\t" << end_ts - timestamp << std::endl;
  }

  // Loop while listening for completed responses.
  // Prints out the response from the server.
  int AsyncCompleteRpc() {
    pthread_t self = pthread_self();
    cpu_set_t cpuset;
    CPU_ZERO(&cpuset);
    CPU_SET(1, &cpuset);
    int rc = pthread_setaffinity_np(self, sizeof(cpu_set_t), &cpuset);
    void* got_tag;
    bool ok = false;
    int num_complete = 0;
    // Block until the next result is available in the completion queue "cq".
    // std::cout << "waiting" << std::endl;
    while(true) {
        // std::cout<< "got resp\n";
        // The tag in this example is the memory location of the call object
        uint32_t start_block = rdtsc();
        cq_.Next(&got_tag, &ok );
        uint32_t end_block = rdtsc();
        // std::cout <<"time waiting at queue\t" << (end_block-start_block)/4.0 << " ns \n";
        uint32_t curr_ts = rdtsc();
        AsyncClientCall* call = static_cast<AsyncClientCall*>(got_tag);

        // Verify that the request was completed successfully. Note that "ok"
        // corresponds solely to the request for updates introduced by Finish().
        GPR_ASSERT(ok);

        if (call->status.ok()) {
            if (call->type == SET) {
                // std::cout << "SET received: " << call->set_reply.status() << std::endl;
                kvs_rpc::SetResponse* response = new kvs_rpc::SetResponse;
                *response = call->set_reply;
                set_response_queue.push_back(response);
                uint32_t response_ts = response->timestamp();
                // std::cout << "set\t" << (response_ts) << "\t" << curr_ts << std::endl;
                latencies.push_back(curr_ts - response_ts);
                // latencies.push_back(response->timestamp());
            } else if (call->type == GET) {
                // std::cout << "GET received: " << call->get_reply.status() << std::endl;
                kvs_rpc::GetResponse* response = new kvs_rpc::GetResponse;
                // std::cout << "Get\t" << (curr_ts - response->timestamp()) / 4.0 << " ns" << std::endl;
                latencies.push_back(curr_ts - response->timestamp());
                *response = call->get_reply;
                get_response_queue.push_back(response);
            }
            num_complete++;
        }
        else
            std::cout << "RPC failed" << std::endl;

        // Once we're complete, deallocate the call object.
        delete call;
        uint32_t end_ts = rdtsc();
        // std::cout << "resp processing = " << (end_ts - start_block)/4 << std::endl;
    }
    
    return num_complete;
  }

    kvs_rpc::SetResponse set_response() {
        if (set_response_queue.size() == 0) {
            assert(false);
        }
        kvs_rpc::SetResponse response = *set_response_queue[0];
        set_response_queue.erase(set_response_queue.begin());
        return response;
    }


    kvs_rpc::GetResponse get_response() {
        if (get_response_queue.size() == 0) {
            assert(false);
        }
        kvs_rpc::GetResponse response = *get_response_queue[0];
        get_response_queue.erase(get_response_queue.begin());
        return response;
    }

    size_t get_queue_size() {
        return get_response_queue.size();
    }

    size_t set_queue_size() {
        return set_response_queue.size();
    }

    void clear_queues() {
        get_response_queue.clear();
        set_response_queue.clear();
        latencies.clear();
    }

    std::vector<uint32_t> latencies;


 private:
  // struct for keeping state and data information
  struct AsyncClientCall {
    // Container for the data we expect from the server.
    int type = 0;

    kvs_rpc::SetResponse set_reply;
    kvs_rpc::GetResponse get_reply;

    // Context for the client. It could be used to convey extra information to
    // the server and/or tweak certain RPC behaviors.
    ClientContext context;

    // Storage for the status of the RPC upon completion.
    Status status;

    std::unique_ptr<ClientAsyncResponseReader<kvs_rpc::SetResponse>> set_response_reader;
    std::unique_ptr<ClientAsyncResponseReader<kvs_rpc::GetResponse>> get_response_reader;

  };

  // Out of the passed in Channel comes the stub, stored here, our view of the
  // server's exposed services.
  std::unique_ptr<KeyValueStore::Stub> stub_;
  std::vector<kvs_rpc::SetResponse*> set_response_queue;
  std::vector<kvs_rpc::GetResponse*> get_response_queue;

  // The producer-consumer queue we use to communicate asynchronously with the
  // gRPC runtime.
  CompletionQueue cq_;
};

int benchmark(const std::vector<KvsClient*>& rpc_clients,
                     const std::vector<std::string>& param);

int run_set_get_benchmark(KvsClient* rpc_client,
	                             const std::vector<std::pair<std::string, std::string>>& dataset,
                                 int thread_id,
                                 size_t num_iterations,
                                 double cycles_in_ns,
                                 uint64_t starting_key,
                                 const std::vector<uint32_t>& set_get_distr,
                                 size_t set_get_fraction,
                                 size_t set_get_req_delay);

void print_latency(std::vector<uint32_t>& latency_records,
                          size_t thread_id,
                          double cycles_in_ns);

double rdtsc_in_ns();

#endif
