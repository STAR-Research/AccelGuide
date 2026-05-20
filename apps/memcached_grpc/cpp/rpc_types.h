
#ifndef _RPC_TYPES_H_
#define _RPC_TYPES_H_

struct SetRequest_ {
	uint32_t timestamp;
	char key[16];
	char value[32];
};

struct SetResponse_ {
	uint32_t timestamp;
	uint8_t status;
};

struct GetRequest_ {
	uint32_t timestamp;
	char key[16];
};

struct GetResponse_ {
	uint32_t timestamp;
	uint8_t status;
	char value[32];
};

struct PopulateRequest_ {
	char dataset[48];
};

struct PopulateResponse_ {
	char status[48];
};

#endif	// _RPC_TYPES_H_
