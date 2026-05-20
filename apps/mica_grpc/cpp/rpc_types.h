
#ifndef _RPC_TYPES_H_
#define _RPC_TYPES_H_

struct SetRequest {
	uint32_t timestamp;
	char key[16];
	char value[32];
};

struct SetResponse {
	uint32_t timestamp;
	uint8_t status;
};

struct GetRequest {
	uint32_t timestamp;
	char key[16];
};

struct GetResponse {
	uint32_t timestamp;
	uint8_t status;
	char value[32];
};

struct PopulateRequest {
	char dataset[48];
};

struct PopulateResponse {
	char status[48];
};

#endif	// _RPC_TYPES_H_
