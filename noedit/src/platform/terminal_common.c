#include "terminal_common.h"

#include <stddef.h>
#include <string.h>

#include "unicode_width.h"
#include "terminal_platform.h"

static int in_ranges(uint32_t value, const noedit_width_range *ranges, size_t count) {
    size_t low = 0;
    size_t high = count;
    while (low < high) {
        size_t mid = low + (high - low) / 2;
        if (value < ranges[mid].first) high = mid;
        else if (value > ranges[mid].last) low = mid + 1;
        else return 1;
    }
    return 0;
}

int noedit_utf8_decode(const char *text, int64_t length, uint32_t *codepoint, int64_t *used) {
    if (text == NULL || length <= 0 || codepoint == NULL || used == NULL) return 0;
    const unsigned char *s = (const unsigned char *)text;
    unsigned char c = s[0];
    if (c < 0x80) {
        *codepoint = c;
        *used = 1;
        return 1;
    }
    int64_t need;
    uint32_t value;
    uint32_t minimum;
    if (c >= 0xc2 && c <= 0xdf) {
        need = 1;
        value = c & 0x1f;
        minimum = 0x80;
    } else if (c >= 0xe0 && c <= 0xef) {
        need = 2;
        value = c & 0x0f;
        minimum = 0x800;
    } else if (c >= 0xf0 && c <= 0xf4) {
        need = 3;
        value = c & 0x07;
        minimum = 0x10000;
    } else {
        return 0;
    }
    if (length < need + 1) return 0;
    for (int64_t i = 1; i <= need; i++) {
        unsigned char d = s[i];
        if ((d & 0xc0) != 0x80) return 0;
        value = (value << 6) | (d & 0x3f);
    }
    if (value < minimum || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff)) return 0;
    *codepoint = value;
    *used = need + 1;
    return 1;
}

int noedit_utf8_encode(uint32_t codepoint, char out[4]) {
    if (codepoint > 0x10ffff || (codepoint >= 0xd800 && codepoint <= 0xdfff)) return 0;
    if (codepoint < 0x80) {
        out[0] = (char)codepoint;
        return 1;
    }
    if (codepoint < 0x800) {
        out[0] = (char)(0xc0 | (codepoint >> 6));
        out[1] = (char)(0x80 | (codepoint & 0x3f));
        return 2;
    }
    if (codepoint < 0x10000) {
        out[0] = (char)(0xe0 | (codepoint >> 12));
        out[1] = (char)(0x80 | ((codepoint >> 6) & 0x3f));
        out[2] = (char)(0x80 | (codepoint & 0x3f));
        return 3;
    }
    out[0] = (char)(0xf0 | (codepoint >> 18));
    out[1] = (char)(0x80 | ((codepoint >> 12) & 0x3f));
    out[2] = (char)(0x80 | ((codepoint >> 6) & 0x3f));
    out[3] = (char)(0x80 | (codepoint & 0x3f));
    return 4;
}

int64_t noedit_utf8_to_utf16(const char *text, int64_t length, uint16_t *out, int64_t cap) {
    int64_t offset = 0;
    int64_t written = 0;
    while (offset < length) {
        uint32_t cp;
        int64_t used;
        if (!noedit_utf8_decode(text + offset, length - offset, &cp, &used)) return -1;
        offset += used;
        if (cp <= 0xffff) {
            if (out != NULL && written + 1 > cap) return -2;
            if (out != NULL) out[written] = (uint16_t)cp;
            written++;
        } else {
            if (out != NULL && written + 2 > cap) return -2;
            cp -= 0x10000;
            if (out != NULL) {
                out[written] = (uint16_t)(0xd800 | (cp >> 10));
                out[written + 1] = (uint16_t)(0xdc00 | (cp & 0x3ff));
            }
            written += 2;
        }
    }
    return written;
}

int64_t noedit_utf16_to_utf8(const uint16_t *text, int64_t length, char *out, int64_t cap) {
    int64_t offset = 0;
    int64_t written = 0;
    while (offset < length) {
        uint32_t cp = text[offset++];
        if (cp >= 0xd800 && cp <= 0xdbff) {
            if (offset >= length || text[offset] < 0xdc00 || text[offset] > 0xdfff) return -1;
            cp = 0x10000 + ((cp - 0xd800) << 10) + (text[offset++] - 0xdc00);
        } else if (cp >= 0xdc00 && cp <= 0xdfff) {
            return -1;
        }
        char encoded[4];
        int count = noedit_utf8_encode(cp, encoded);
        if (count == 0 || (out != NULL && written + count > cap)) return -2;
        if (out != NULL) memcpy(out + written, encoded, (size_t)count);
        written += count;
    }
    return written;
}

uint64_t noedit_hash_bytes_raw(const char *text, int64_t length) {
    uint64_t hash = UINT64_C(1469598103934665603);
    const unsigned char *s = (const unsigned char *)text;
    for (int64_t i = 0; i < length; i++) {
        hash ^= s[i];
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

int64_t noedit_strlen(const char *text) {
    return (int64_t)strlen(text);
}

int64_t noedit_utf8_valid(const char *text, int64_t length) {
    int64_t offset = 0;
    while (offset < length) {
        uint32_t cp;
        int64_t used;
        if (!noedit_utf8_decode(text + offset, length - offset, &cp, &used)) return 0;
        offset += used;
    }
    return 1;
}

int64_t noedit_hash_bytes(const char *text, int64_t length) {
    return (int64_t)(noedit_hash_bytes_raw(text, length) & UINT64_C(0x7fffffffffffffff));
}

int64_t noedit_wcwidth(int64_t codepoint) {
    if (codepoint < 0 || codepoint > 0x10ffff) return 1;
    uint32_t value = (uint32_t)codepoint;
    if (value < 0x20 || (value >= 0x7f && value < 0xa0)) return 1;
    if (in_ranges(value, noedit_zero_width_ranges,
                  sizeof(noedit_zero_width_ranges) / sizeof(noedit_zero_width_ranges[0]))) return 0;
    if (in_ranges(value, noedit_wide_ranges,
                  sizeof(noedit_wide_ranges) / sizeof(noedit_wide_ranges[0]))) return 2;
    return 1;
}
