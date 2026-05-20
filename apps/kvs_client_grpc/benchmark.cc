#include "benchmark.h"

#include <algorithm>
#include <cstring>
#include <fstream>
#include <unistd.h>
#include <iostream>
#include <thread>

#include "../mica_grpc/mica/zipf.h"
#include "rpc_types.h"

// #include "utils.h"

// static uint64_t rdtsc() {
//   unsigned int lo, hi;
//   __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
//   return ((uint64_t)hi << 32) | lo;
// }


double rdtsc_in_ns() {
    uint64_t a = rdtsc();
    sleep(1);
    uint64_t b = rdtsc();

    return (b - a)/1000000000.0;
}

bool sortbysec(const uint64_t &a, const uint64_t &b) {
    return a < b;
}

void print_latency(std::vector<uint32_t>& latency_records,
                          size_t thread_id,
                          double cycles_in_ns) {
    std::cout << latency_records.size() << std::endl;
    std::sort(latency_records.begin(), latency_records.end(), sortbysec);
    std::cout << "smallest=" << latency_records[0]/cycles_in_ns << std::endl;
    std::cout << "smallest=" << latency_records[latency_records.size()-1]/cycles_in_ns << std::endl;

    std::cout << "***** latency results for thread #" << thread_id
              << " *****" << std::endl;
    std::cout << "  total records= " << latency_records.size() << std::endl;
    std::cout << "  median= "
              << latency_records[latency_records.size()*0.5]/cycles_in_ns
              << " ns" << std::endl;
    std::cout << "  90th= "
              << latency_records[latency_records.size()*0.9]/cycles_in_ns
              << " ns" << std::endl;
    std::cout << "  99th= "
              << latency_records[latency_records.size()*0.99]/cycles_in_ns
              << " ns" << std::endl;
}

int do_listen(KvsClient* client) {
    client->AsyncCompleteRpc();
    return 0;
}

int benchmark(const std::vector<KvsClient*>& rpc_clients,
                     const std::vector<std::string>& param) {
    if (param.size() != 7) {
        std::cout << "wrong format of the `benchmark` comand" << std::endl;
        return 1;
    }


    double cycles_in_ns = rdtsc_in_ns();
    std::cout << "benchmark > cycles in ns: " << cycles_in_ns << std::endl;

    // Params
    size_t num_of_benchmark_threads = std::stoi(param[1]); 
    num_of_benchmark_threads = 1;
    size_t num_of_requests = std::stoi(param[2]);
    const char* dataset_file_name = param[3].c_str();
    const char* dst_file_name = param[4].c_str();
    size_t set_get_fraction = std::stoi(param[5]);
    size_t set_get_req_delay = std::stoi(param[6]);

    if (num_of_benchmark_threads > rpc_clients.size()) {
        std::cout << "benchmark > trying to run benchmark with more threads"
                                        " than actually provisioned" << std::endl;
        return 1;
    }

    // Load dataset
    std::cout << "benchmark > loading dataset" << std::endl;
    std::vector<std::pair<std::string, std::string>> dataset;
    std::ifstream dataset_file;
    dataset_file.open(dataset_file_name);

    std::string line;
    if (dataset_file.is_open()) {
        // read sizes
        if (!getline(dataset_file, line)) {
            std::cout << "benchmark > first line is not found" << std::endl;
            return 1;
        }
        size_t key_size = std::stoi(line);

        if (!getline(dataset_file, line)) {
            std::cout << "benchmark > second line is not found" << std::endl;
            return 1;
        }
        size_t value_size = std::stoi(line);

        if (!getline(dataset_file, line)) {
            std::cout << "benchmark > third line is not found" << std::endl;
            return 1;
        }
        size_t number_of_samples = std::stoi(line);

        while (getline(dataset_file, line)) {
            size_t d = line.find(':');
            dataset.push_back(std::make_pair(line.substr(0, d),
                                             line.substr(d+1, line.size())));
        }

        assert(dataset.size() == number_of_samples);
        assert(dataset[0].first.size() == key_size);
        assert(dataset[0].second.size() == value_size);

    } else {
        std::cout << "benchmark > failed to open dataset file" << std::endl;
        return 1;
    }

    std::cout << "benchmark > dataset loaded, size= " << dataset.size() << std::endl;
    for(int i=0; i<10; ++i) {
        std::cout << "<" << dataset[i].first << ", " << dataset[i].second << ">" << std::endl;
    }
    std::cout << "..." << std::endl;

    // Load distribution
    std::cout << "benchmark > loading distribution" << std::endl;
    std::vector<uint32_t> set_get_distr;

    struct zipf_gen_state zipf_state;
    mehcached_zipf_init(&zipf_state, 10000000, 0.9999, 123456);

    for(size_t i=0; i<10000000; ++i) {
        set_get_distr.push_back(mehcached_zipf_next(&zipf_state) % 10000000);
    }

    //std::ifstream distr_file;
    //distr_file.open(dst_file_name);
//
    //if (distr_file.is_open()) {
    //    while (getline(distr_file, line)) {
    //        set_get_distr.push_back(std::stoi(line.c_str()));
    //    }
    //} else {
    //    std::cout << "benchmark > failed to open distribution file" << std::endl;
    //    return 1;
    //}

    std::cout << "benchmark > distribution loaded" << std::endl;
    for(int i=0; i<100; ++i) {
        std::cout << set_get_distr[i] << " ";
    }
    std::cout << "..." << std::endl;
	std::cout << "benchmark > running with delay=" << set_get_req_delay << std::endl;
    // Run client threads
    std::vector<std::thread> threads;
    for (int thread_id=0; thread_id<num_of_benchmark_threads; ++thread_id) {
        std::thread thr = std::thread(&run_set_get_benchmark,
                                      rpc_clients[thread_id],
                                      std::ref(dataset),
                                      thread_id,
                                      num_of_requests,
                                      cycles_in_ns,
                                      thread_id*num_of_requests,
                                      std::ref(set_get_distr),
                                      set_get_fraction,
                                      set_get_req_delay);
        threads.push_back(std::move(thr));
    }

    for (auto& thr: threads) {
        thr.join();
    }

    return 0;
}

int run_set_get_benchmark(KvsClient* rpc_client,
                          const std::vector<std::pair<std::string, std::string>>& dataset,
                          int thread_id,
                          size_t num_iterations,
                          double cycles_in_ns,
                          uint64_t starting_key,
                          const std::vector<uint32_t>& set_get_distr,
                          size_t set_get_fraction,
                          size_t set_get_req_delay) {
    // Warm-up benchmark
   std::cout << "benchmark > doing warm-up" << std::endl;
   static const size_t warm_up_iterations = 100;
   static const size_t warm_up_delay = 1000;

//    for(int i=0; i<warm_up_iterations; ++i) {
//        if (i%5 == 0) {
//            SetRequest req;
//            req.timestamp = rdtsc();
//            sprintf(req.key, dataset[i].first.c_str());
//            sprintf(req.value, dataset[i].second.c_str());
//            rpc_client->set(req.timestamp, req.key, req.value);
//        } else {
//            GetRequest req;
//            req.timestamp = rdtsc();
//            sprintf(req.key, dataset[i].first.c_str());
//             rpc_client->get(req.timestamp, req.key);
//        }

    //    // Blocking delay to control rps rate
    //    for (int delay=0; delay<warm_up_delay; ++delay) {
    //        asm("");
//     //    }
//     usleep(1000);
//    }

    //cq->clear_latency_records();
    // std::cout << "warmup over" << std::endl;
    rpc_client->clear_queues();
    pthread_t self = pthread_self();
    cpu_set_t cpuset;
    CPU_ZERO(&cpuset);
    CPU_SET(4, &cpuset);
    int rc = pthread_setaffinity_np(self, sizeof(cpu_set_t), &cpuset);

    std::cout << "benchmark > doing set/get = " << 100/set_get_fraction << "/"
              << 100 - (100/set_get_fraction) << std::endl;

    for(int i=0; i<num_iterations; ++i) {
        if( i == 0) {
            std::cout << "First sent at " << rdtsc() << std::endl;
        }
        if (false) {
            GetRequest req;
           // sprintf(req.key, dataset[set_get_distr[i%50000000]+1000*thread_id].first.c_str());
            size_t data = set_get_distr[i%10000000]+1000000*thread_id;
            memcpy(req.key, &data, 8);
            req.timestamp = rdtsc();
            rpc_client->get(req.timestamp, req.key);
        } else {
            SetRequest req;
            //sprintf(req.key, dataset[set_get_distr[i%50000000]+1000*thread_id].first.c_str());
            //sprintf(req.value, dataset[set_get_distr[i%50000000]+1000*thread_id].second.c_str());
            size_t data = set_get_distr[i%10000000]+1000000*thread_id;
            memcpy(req.key, &data, 8);
            memcpy(req.value, &data, 8);
            req.timestamp = rdtsc();
            rpc_client->set(req.timestamp, req.key, req.value);
        }

        // Blocking delay to control rps rate
        for (int delay=0; delay<set_get_req_delay; ++delay) {
            asm("");
            // if (delay % 100 == 0){
            //     std::cout << "delay=" << delay << std::endl;
            // }
        }
        // usleep(set_get_req_delay);
    }
    std::cout << "done sending requests\n";
    // Wait a bit
    sleep(1);
    // for(int i = 0; i < num_iterations; i++) {
    //     rpc_client->AsyncCompleteRpc();
    // }

    // Get data
    size_t cq_size = rpc_client->get_queue_size() + rpc_client->set_queue_size();
    std::cout << "Thread #" << thread_id
              << ": CQ size= " << cq_size << std::endl;
//    if (cq_size > 100) {
//        for (int i=0; i<100; ++i) {
//            std::cout << *(size_t*)(reinterpret_cast<GetResponse*>(cq->pop_response().argv)->value) << std::endl;
//        }
//    }
//    std::cout << "..." << std::endl;

    // Check for correctness
    size_t errors = 0;
    for(size_t i=0; i<rpc_client->set_queue_size(); ++i) {
        if (rpc_client->set_response().status() == 1) {
            ++errors;
        }
    }

    for(size_t i=0; i<rpc_client->get_queue_size(); ++i) {
        if (rpc_client->get_response().status() == 1) {
            ++errors;
        }
    }

    std::cout << "Errors found: " << errors << std::endl;

    // Print Latencies
    // auto latency_records = cq->get_latency_records();
    auto latency_records = rpc_client->latencies;
    print_latency(latency_records, thread_id, cycles_in_ns);

    return 0;
}
