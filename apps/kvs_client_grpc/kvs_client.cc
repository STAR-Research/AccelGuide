#include <unistd.h>

#include <cassert>
#include <cinttypes>
#include <csignal>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <sstream>
#include <vector>
#include <thread>

#include "benchmark.h"
#include "rpc_call.h"
#include "CLI11.hpp"




// Timeout
static constexpr size_t t_out = 1000;

// Ctl-C handler
static volatile int keepRunning = 1;

void intHandler(int dummy) {
    keepRunning = 0;
}

static void shell_loop(std::vector<KvsClient*>& rpc_clients);

int main(int argc, char* argv[]) {
    // Parse input
    CLI::App app{"KVS client"};
    size_t num_of_threads;
    app.add_option("-t, --threads", num_of_threads, "number of threads")->required();

    CLI11_PARSE(app, argc, argv);


		std::string target_str = "target";
    sleep(1);

    // Provision RPC clients/threads
    // Open connections on each client
    std::vector<KvsClient*> rpc_clients;
    std::vector<std::thread> listeners;
    for (int i=0; i<num_of_threads; ++i) {
        std::string server_address("unix-abstract:grpc%00abstract");

        // KvsClient* kvs = new KvsClient(grpc::CreateChannel("0.0.0.0:3138", grpc::InsecureChannelCredentials()));
         grpc::ChannelArguments args;
         // Set the default compression algorithm for the channel.
         args.SetCompressionAlgorithm(GRPC_COMPRESS_GZIP);

        KvsClient* kvs = new KvsClient(grpc::CreateCustomChannel(server_address, grpc::InsecureChannelCredentials(), args));


        rpc_clients.push_back(kvs);
        std::thread listener(&KvsClient::AsyncCompleteRpc, rpc_clients[i]);
        listeners.push_back(std::move(listener));

        // Open connection
    }
    
    // Run interactive shell
    shell_loop(rpc_clients);

    for(int i = 0; i < num_of_threads; i++) {
        listeners[i].join();
    }
    return 0;
}

static void shell_loop(std::vector<KvsClient*>& rpc_clients) {
    std::cout << "Welcome to KVS shell" << std::endl;

    size_t batch_size = 1;
    size_t dummy_requests = batch_size - 1;

    std::cout << "Nic is configured with the batch of " << batch_size
              << ", make sure to have enough of requests to fulfill the batch"
              << std::endl;

    while (keepRunning) {
        char cmd[1000];

        std::cout << "> ";
        std::cin.getline(cmd, sizeof(cmd));

        std::istringstream iss(cmd);
        std::vector<std::string> words((std::istream_iterator<std::string>(iss)),
                                         std::istream_iterator<std::string>());

        if (words.size() < 1) {
            std::cout << "wrong comand" << std::endl;
            continue;
        }

        if (words[0] == "set") {
            // do set
            if (words.size() != 4) {
                std::cout << "wrong format of the `set` comand" << std::endl;
                continue;
            }

            int client_id = std::stoi(words[1]);
            std::string key = words[2];
            std::string value = words[3];

            if (client_id > rpc_clients.size() - 1) {
                std::cout << "client id is to high" << std::endl;
                continue;
            }

  					std::string user("world");
            uint32_t ts = static_cast<uint32_t>(rdtsc());
            rpc_clients[client_id]->set(ts, key, value);  // The actual RPC call!
            // rpc_clients[client_id]->set(set_req);

            // auto cq = rpc_clients[client_id]->get_completion_queue();

            size_t i = 0;
            int num_complete = 0;
            while(num_complete == 0 && i < t_out) {
                ++i;
                num_complete += rpc_clients[client_id]->AsyncCompleteRpc();
                usleep(1000);
            }

            if (num_complete == 0) {
                std::cout << "> set did not return anything" << std::endl;
            } else {
                std::cout << "> set returned: "
                          << rpc_clients[client_id]->set_response().status() << std::endl;
            }

        } else if (words[0] == "get") {
            // do get
            if (words.size() != 3) {
                std::cout << "wrong format of the `get` comand" << std::endl;
                continue;
            }

            int client_id = std::stoi(words[1]);
            std::string key = words[2];

            if (client_id > rpc_clients.size() - 1) {
                std::cout << "client id is to high" << std::endl;
                continue;
            }

            uint32_t ts = static_cast<uint32_t>(rdtsc());
            rpc_clients[client_id]->get(ts, key);

            size_t i = 0;
            int num_complete = 0;
            while(num_complete == 0 && i < t_out) {
                ++i;
                num_complete += rpc_clients[client_id]->AsyncCompleteRpc();
                usleep(1000);
            }

            if (num_complete == 0) {
                std::cout << "> get did not return anything" << std::endl;
            } else {
                std::cout << "> get returned: "
                          << rpc_clients[client_id]->get_response().value() << std::endl;
            }

        }
        else if (words[0] == "benchmark") {
            // do benchmark
            if (benchmark(rpc_clients, words) != 0) {
                std::cout << "benchmark failed" << std::endl;
                continue;
            } else {
                std::cout << "benchmark finished" << std::endl;
            }

        } else {
            std::cout << "unknows command" << std::endl;
            continue;
        }
    }
}
