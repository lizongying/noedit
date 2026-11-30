#ifndef NOEDIT_TERMINAL_COMMON_H
#define NOEDIT_TERMINAL_COMMON_H

#include <stdint.h>

int noedit_utf8_decode(const char *text, int64_t length, uint32_t *codepoint, int64_t *used);
int noedit_utf8_encode(uint32_t codepoint, char out[4]);
int64_t noedit_utf8_to_utf16(const char *text, int64_t length, uint16_t *out, int64_t cap);
int64_t noedit_utf16_to_utf8(const uint16_t *text, int64_t length, char *out, int64_t cap);
uint64_t noedit_hash_bytes_raw(const char *text, int64_t length);

#endif
