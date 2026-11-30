#ifndef NOEDIT_TERMINAL_PLATFORM_H
#define NOEDIT_TERMINAL_PLATFORM_H

#include <stdint.h>

#define NOEDIT_PLATFORM_POSIX 1
#define NOEDIT_PLATFORM_WINDOWS 2

int64_t noedit_tty_enter(int64_t fd);
void noedit_tty_leave(int64_t fd);
int64_t noedit_tty_size(int64_t fd);
int64_t noedit_poll(int64_t fd, int64_t timeout_ms);
int64_t noedit_signal_number(void);
int64_t noedit_read_input(int64_t fd, char *out, int64_t cap);
int64_t noedit_wcwidth(int64_t codepoint);
int64_t noedit_sync_dir(const char *path);
int64_t noedit_temp_create(const char *dir, const char *prefix, char *out, int64_t cap);
int64_t noedit_getpid(void);
int64_t noedit_monotonic_ms(void);
int64_t noedit_write_all(int64_t fd, const char *data, int64_t length);
int64_t noedit_strlen(const char *text);
int64_t noedit_isatty(int64_t fd);
int64_t noedit_utf8_valid(const char *text, int64_t length);
int64_t noedit_fsync(int64_t fd);
int64_t noedit_fchmod(int64_t fd, int64_t mode);
int64_t noedit_chmod(const char *path, int64_t mode);
int64_t noedit_unlink(const char *path);
int64_t noedit_stat_field(const char *path, int64_t field);
int64_t noedit_hash_bytes(const char *text, int64_t length);
int64_t noedit_hash_file(const char *path);
int64_t noedit_getenv(const char *name, char *out, int64_t cap);
int64_t noedit_is_regular(const char *path);
int64_t noedit_load_file(const char *path, char *out, int64_t cap);
int64_t noedit_default_file_mode(void);
int64_t noedit_save_atomic(const char *path, const char *data, int64_t length, int64_t default_mode);
int64_t noedit_platform_id(void);

#endif
