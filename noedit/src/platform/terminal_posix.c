#define _XOPEN_SOURCE 700
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#include "terminal_posix.h"
#include "terminal_common.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <termios.h>
#include <unistd.h>
#include <sys/xattr.h>
#if defined(__APPLE__)
#include <mach/mach_time.h>
#endif

static struct termios saved_termios;
static int termios_saved = 0;
static int terminal_fd = -1;
static volatile sig_atomic_t pending_signal = 0;

static void signal_handler(int signo) {
    pending_signal = signo;
}

static void cleanup_handler(void) {
    noedit_tty_leave(-1);
}

static int install_signals(void) {
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    action.sa_handler = signal_handler;
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGWINCH, &action, NULL) != 0) return -1;
    if (sigaction(SIGINT, &action, NULL) != 0) return -1;
    if (sigaction(SIGTERM, &action, NULL) != 0) return -1;
    if (sigaction(SIGHUP, &action, NULL) != 0) return -1;
    return 0;
}

int64_t noedit_tty_enter(int64_t fd) {
    if (termios_saved && terminal_fd == fd) return 0;
    if (termios_saved) noedit_tty_leave(terminal_fd);
    if (tcgetattr((int)fd, &saved_termios) != 0) return -1;

    struct termios raw = saved_termios;
    raw.c_iflag &= ~(IGNBRK | BRKINT | PARMRK | ISTRIP | INLCR | IGNCR | ICRNL | IXON);
    raw.c_oflag &= ~OPOST;
    raw.c_lflag &= ~(ECHO | ECHONL | ICANON | ISIG | IEXTEN);
    raw.c_cflag &= ~(CSIZE | PARENB);
    raw.c_cflag |= CS8;
    raw.c_cc[VMIN] = 1;
    raw.c_cc[VTIME] = 0;
    if (tcsetattr((int)fd, TCSAFLUSH, &raw) != 0) return -1;

    terminal_fd = (int)fd;
    termios_saved = 1;
    pending_signal = 0;
    if (install_signals() != 0) {
        noedit_tty_leave(fd);
        return -1;
    }
    atexit(cleanup_handler);
    return 0;
}

void noedit_tty_leave(int64_t fd) {
    if (termios_saved && (fd < 0 || terminal_fd == fd)) {
        tcsetattr(terminal_fd, TCSAFLUSH, &saved_termios);
        termios_saved = 0;
        terminal_fd = -1;
    }
}

int64_t noedit_tty_size(int64_t fd) {
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    if (ioctl((int)fd, TIOCGWINSZ, &ws) != 0 || ws.ws_row == 0 || ws.ws_col == 0) {
        return (24 << 16) | 80;
    }
    return ((int64_t)ws.ws_row << 16) | ws.ws_col;
}

int64_t noedit_poll(int64_t fd, int64_t timeout_ms) {
    struct pollfd pfd;
    pfd.fd = (int)fd;
    pfd.events = POLLIN;
    pfd.revents = 0;
    int rc = poll(&pfd, 1, (int)timeout_ms);
    if (rc < 0) {
        if (errno == EINTR && pending_signal != 0) return -pending_signal;
        return -1;
    }
    if (pending_signal != 0) {
        int signo = pending_signal;
        pending_signal = 0;
        return -signo;
    }
    if (rc > 0 && (pfd.revents & (POLLIN | POLLHUP | POLLERR))) return 1;
    return 0;
}

int64_t noedit_signal_number(void) {
    return pending_signal;
}

int64_t noedit_read_input(int64_t fd, char *out, int64_t cap) {
    if (cap <= 0) return 0;
    ssize_t count;
    do {
        count = read((int)fd, out, (size_t)cap);
    } while (count < 0 && errno == EINTR);
    return count < 0 ? -1 : (int64_t)count;
}

int64_t noedit_sync_dir(const char *path) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    int rc = fsync(fd);
    int saved = errno;
    close(fd);
    errno = saved;
    return rc;
}

int64_t noedit_temp_create(const char *dir, const char *prefix, char *out, int64_t cap) {
    if (cap < 4096) return -1;
    int n = snprintf(out, (size_t)cap, "%s/.%s.XXXXXX", dir, prefix);
    if (n < 0 || n >= cap) return -1;
    int fd = mkstemp(out);
    if (fd >= 0) fcntl(fd, F_SETFD, FD_CLOEXEC);
    return fd;
}

int64_t noedit_getpid(void) {
    return (int64_t)getpid();
}

int64_t noedit_monotonic_ms(void) {
    struct timespec ts;
#if defined(CLOCK_MONOTONIC)
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
#else
    mach_timebase_info_data_t info;
    mach_timebase_info(&info);
    uint64_t ticks = mach_absolute_time();
    uint64_t nanos = ticks * info.numer / info.denom;
    ts.tv_sec = (time_t)(nanos / 1000000000ULL);
    ts.tv_nsec = (long)(nanos % 1000000000ULL);
#endif
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

int64_t noedit_write_all(int64_t fd, const char *data, int64_t length) {
    int64_t offset = 0;
    while (offset < length) {
        ssize_t n = write((int)fd, data + offset, (size_t)(length - offset));
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        if (n == 0) break;
        offset += (int64_t)n;
    }
    return offset;
}

int64_t noedit_isatty(int64_t fd) {
    return isatty((int)fd) ? 1 : 0;
}

int64_t noedit_fsync(int64_t fd) {
    return fsync((int)fd);
}

int64_t noedit_fchmod(int64_t fd, int64_t mode) {
    return fchmod((int)fd, (mode_t)(mode & 07777));
}

int64_t noedit_chmod(const char *path, int64_t mode) {
    return chmod(path, (mode_t)(mode & 07777));
}

int64_t noedit_unlink(const char *path) {
    return unlink(path);
}

int64_t noedit_stat_field(const char *path, int64_t field) {
    struct stat st;
    if (stat(path, &st) != 0) return errno == ENOENT ? -2 : -1;
    switch (field) {
        case 0: return (int64_t)st.st_mode;
        case 1: return (int64_t)st.st_size;
#if defined(__APPLE__)
        case 2: return (int64_t)st.st_mtimespec.tv_sec;
        case 3: return (int64_t)st.st_mtimespec.tv_nsec;
        case 4: return (int64_t)st.st_ctimespec.tv_sec;
        case 5: return (int64_t)st.st_ctimespec.tv_nsec;
#else
        case 2: return (int64_t)st.st_mtim.tv_sec;
        case 3: return (int64_t)st.st_mtim.tv_nsec;
        case 4: return (int64_t)st.st_ctim.tv_sec;
        case 5: return (int64_t)st.st_ctim.tv_nsec;
#endif
        case 6: return (int64_t)st.st_ino;
        case 7: return (int64_t)st.st_dev;
        case 8: return (int64_t)st.st_nlink;
        case 9: return (int64_t)st.st_uid;
        case 10: return (int64_t)st.st_gid;
        default: return -1;
    }
}

int64_t noedit_hash_file(const char *path) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    struct stat st;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        close(fd);
        return -1;
    }
    unsigned char buffer[65536];
    uint64_t hash = UINT64_C(1469598103934665603);
    for (;;) {
        ssize_t count = read(fd, buffer, sizeof(buffer));
        if (count < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return -1;
        }
        if (count == 0) break;
        for (ssize_t i = 0; i < count; i++) {
            hash ^= buffer[i];
            hash *= UINT64_C(1099511628211);
        }
    }
    if (close(fd) != 0) return -1;
    return (int64_t)(hash & UINT64_C(0x7fffffffffffffff));
}

int64_t noedit_getenv(const char *name, char *out, int64_t cap) {
    const char *value = getenv(name);
    if (value == NULL) return 0;
    size_t n = strlen(value);
    if (n >= (size_t)cap) return -1;
    memcpy(out, value, n + 1);
    return (int64_t)n;
}

int64_t noedit_is_regular(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISREG(st.st_mode) ? 1 : 0;
}

int64_t noedit_load_file(const char *path, char *out, int64_t cap) {
    if (cap <= 0) return -3;
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    struct stat st;
    if (fstat(fd, &st) != 0) {
        close(fd);
        return -1;
    }
    if (!S_ISREG(st.st_mode)) {
        close(fd);
        return -2;
    }
    if (st.st_size > cap) {
        close(fd);
        return -3;
    }
    int64_t total = 0;
    while (total < cap) {
        ssize_t n = read(fd, out + total, (size_t)(cap - total));
        if (n < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return -4;
        }
        if (n == 0) break;
        total += (int64_t)n;
        if (total == cap) break;
    }
    close(fd);
    if (total == cap) {
        char extra;
        int fd2 = open(path, O_RDONLY);
        if (fd2 >= 0) {
            ssize_t n = -1;
            if (lseek(fd2, (off_t)cap, SEEK_SET) >= 0) n = read(fd2, &extra, 1);
            close(fd2);
            if (n > 0) return -3;
        }
    }
    return total;
}

int64_t noedit_default_file_mode(void) {
    mode_t mask = umask(0);
    umask(mask);
    return (int64_t)(0666 & ~mask);
}

int64_t noedit_platform_id(void) {
    return NOEDIT_PLATFORM_POSIX;
}

static int noedit_parent_dir(const char *path, char *out, size_t cap) {
    size_t len = strlen(path);
    if (len == 0 || len >= cap) return -1;
    memcpy(out, path, len + 1);
    while (len > 1 && out[len - 1] == '/') out[--len] = '\0';
    char *slash = strrchr(out, '/');
    if (slash == NULL) {
        if (cap < 3) return -1;
        out[0] = '.';
        out[1] = '\0';
        return 0;
    }
    if (slash == out) slash[1] = '\0';
    else *slash = '\0';
    return 0;
}

static int noedit_has_unpreservable_xattrs(const char *path) {
    char names[65536];
    errno = 0;
#if defined(__APPLE__)
    ssize_t count = listxattr(path, names, sizeof(names), 0);
#else
    ssize_t count = listxattr(path, names, sizeof(names));
#endif
    if (count < 0) return errno == ERANGE;
    if (count == 0) return 0;
    ssize_t offset = 0;
    while (offset < count) {
        const char *name = names + offset;
        if (strcmp(name, "com.apple.provenance") != 0) return 1;
        offset += (ssize_t)strlen(name) + 1;
    }
    return 0;
}

int64_t noedit_save_atomic(const char *path, const char *data, int64_t length, int64_t default_mode) {
    char target[PATH_MAX];
    char dir[PATH_MAX];
    char temp[PATH_MAX];
    struct stat before;
    int exists = 1;
    int target_fd = open(path, O_RDONLY);
    if (target_fd >= 0) {
        if (fstat(target_fd, &before) != 0 || !S_ISREG(before.st_mode) || before.st_nlink != 1) {
            close(target_fd);
            return -2;
        }
        close(target_fd);
        if (realpath(path, target) == NULL) return -1;
        if (noedit_has_unpreservable_xattrs(path)) return -12;
    } else {
        exists = 0;
        if (errno != ENOENT) return -1;
        if (strlen(path) >= sizeof(target)) return -1;
        strcpy(target, path);
    }
    if (noedit_parent_dir(target, dir, sizeof(dir)) != 0) return -1;
    int n = snprintf(temp, sizeof(temp), "%s/.noedit.XXXXXX", dir);
    if (n < 0 || n >= (int)sizeof(temp)) return -4;
    int fd = mkstemp(temp);
    if (fd < 0) return -4;
    fcntl(fd, F_SETFD, FD_CLOEXEC);
    int64_t written = noedit_write_all(fd, data, length);
    if (written != length) {
        close(fd);
        unlink(temp);
        return -5;
    }
    int64_t mode = default_mode & 0777;
    if (exists) mode = (int64_t)(before.st_mode & 07777);
    if (fchmod(fd, (mode_t)mode) != 0) {
        close(fd);
        unlink(temp);
        return -6;
    }
    if (fsync(fd) != 0) {
        close(fd);
        unlink(temp);
        return -7;
    }
    if (close(fd) != 0) {
        unlink(temp);
        return -8;
    }
    if (exists) {
        struct stat after;
        if (stat(path, &after) != 0 || after.st_ino != before.st_ino || after.st_dev != before.st_dev ||
            after.st_size != before.st_size
#if defined(__APPLE__)
            || after.st_mtimespec.tv_sec != before.st_mtimespec.tv_sec || after.st_mtimespec.tv_nsec != before.st_mtimespec.tv_nsec ||
            after.st_ctimespec.tv_sec != before.st_ctimespec.tv_sec || after.st_ctimespec.tv_nsec != before.st_ctimespec.tv_nsec
#else
            || after.st_mtim.tv_sec != before.st_mtim.tv_sec || after.st_mtim.tv_nsec != before.st_mtim.tv_nsec ||
            after.st_ctim.tv_sec != before.st_ctim.tv_sec || after.st_ctim.tv_nsec != before.st_ctim.tv_nsec
#endif
            ) {
            unlink(temp);
            return -11;
        }
    } else if (access(path, F_OK) == 0) {
        unlink(temp);
        return -11;
    }
    if (rename(temp, target) != 0) {
        unlink(temp);
        return -9;
    }
    if (noedit_sync_dir(dir) != 0) return -10;
    return 0;
}
