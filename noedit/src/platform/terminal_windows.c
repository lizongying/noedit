#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00
#endif
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#define WIN32_LEAN_AND_MEAN

#include "terminal_windows.h"
#include "terminal_common.h"

#include <windows.h>
#include <conio.h>
#include <fcntl.h>
#include <io.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define NOEDIT_INPUT_CAP 65536

static char input_queue[NOEDIT_INPUT_CAP];
static size_t input_head;
static size_t input_length;
static DWORD saved_input_mode;
static DWORD saved_output_mode;
static int console_ready;
static volatile LONG pending_signal;

static void queue_byte(char value) {
    if (input_length >= NOEDIT_INPUT_CAP) return;
    size_t tail = (input_head + input_length) % NOEDIT_INPUT_CAP;
    input_queue[tail] = value;
    input_length++;
}

static void queue_text(const char *text) {
    while (*text != '\0') queue_byte(*text++);
}

static void queue_bytes(const char *text, size_t length) {
    for (size_t i = 0; i < length; i++) queue_byte(text[i]);
}

static int wide_from_utf8(const char *text, wchar_t **out) {
    int64_t needed = noedit_utf8_to_utf16(text, (int64_t)strlen(text), NULL, 0);
    if (needed < 0) return 0;
    wchar_t *value = (wchar_t *)malloc(((size_t)needed + 1) * sizeof(wchar_t));
    if (value == NULL) return 0;
    if (noedit_utf8_to_utf16(text, (int64_t)strlen(text), (uint16_t *)value, needed) != needed) {
        free(value);
        return 0;
    }
    value[needed] = L'\0';
    *out = value;
    return 1;
}

static char *utf8_from_wide(const wchar_t *text) {
    int64_t length = noedit_utf16_to_utf8((const uint16_t *)text, (int64_t)wcslen(text), NULL, 0);
    if (length < 0) return NULL;
    char *value = (char *)malloc((size_t)length + 1);
    if (value == NULL) return NULL;
    if (noedit_utf16_to_utf8((const uint16_t *)text, (int64_t)wcslen(text), value, length) != length) {
        free(value);
        return NULL;
    }
    value[length] = '\0';
    return value;
}

static HANDLE handle_from_fd(int64_t fd) {
    if (fd == 0) return GetStdHandle(STD_INPUT_HANDLE);
    if (fd == 1) return GetStdHandle(STD_OUTPUT_HANDLE);
    if (fd == 2) return GetStdHandle(STD_ERROR_HANDLE);
    intptr_t value = _get_osfhandle((int)fd);
    return value == -1 ? INVALID_HANDLE_VALUE : (HANDLE)value;
}

static BOOL WINAPI ctrl_handler(DWORD event) {
    if (event == CTRL_C_EVENT) pending_signal = 2;
    else if (event == CTRL_BREAK_EVENT || event == CTRL_CLOSE_EVENT ||
             event == CTRL_LOGOFF_EVENT || event == CTRL_SHUTDOWN_EVENT) pending_signal = 15;
    else return FALSE;
    return TRUE;
}

static void cleanup_console(void) {
    noedit_tty_leave(-1);
}

int64_t noedit_tty_enter(int64_t fd) {
    HANDLE input = handle_from_fd(fd);
    HANDLE output = handle_from_fd(1);
    if (input == INVALID_HANDLE_VALUE || output == INVALID_HANDLE_VALUE) return -1;
    if (console_ready) return 0;
    DWORD input_mode = 0;
    DWORD output_mode = 0;
    if (!GetConsoleMode(input, &input_mode) || !GetConsoleMode(output, &output_mode)) return -1;
    saved_input_mode = input_mode;
    saved_output_mode = output_mode;
    DWORD raw_input = input_mode;
    raw_input &= ~(ENABLE_LINE_INPUT | ENABLE_ECHO_INPUT | ENABLE_PROCESSED_INPUT | ENABLE_QUICK_EDIT_MODE);
    raw_input |= ENABLE_WINDOW_INPUT | ENABLE_EXTENDED_FLAGS;
    if (!SetConsoleMode(input, raw_input)) return -1;
    if (!SetConsoleMode(output, output_mode | ENABLE_VIRTUAL_TERMINAL_PROCESSING)) {
        SetConsoleMode(input, input_mode);
        return -1;
    }
    input_head = 0;
    input_length = 0;
    pending_signal = 0;
    console_ready = 1;
    SetConsoleCtrlHandler(ctrl_handler, TRUE);
    atexit(cleanup_console);
    return 0;
}

void noedit_tty_leave(int64_t fd) {
    (void)fd;
    if (!console_ready) return;
    SetConsoleMode(GetStdHandle(STD_INPUT_HANDLE), saved_input_mode);
    SetConsoleMode(GetStdHandle(STD_OUTPUT_HANDLE), saved_output_mode);
    SetConsoleCtrlHandler(ctrl_handler, FALSE);
    input_head = 0;
    input_length = 0;
    pending_signal = 0;
    console_ready = 0;
}

int64_t noedit_tty_size(int64_t fd) {
    HANDLE output = handle_from_fd(fd < 0 ? 1 : fd);
    CONSOLE_SCREEN_BUFFER_INFO info;
    if (output == INVALID_HANDLE_VALUE || !GetConsoleScreenBufferInfo(output, &info)) return (24 << 16) | 80;
    SHORT rows = (SHORT)(info.srWindow.Bottom - info.srWindow.Top + 1);
    SHORT cols = (SHORT)(info.srWindow.Right - info.srWindow.Left + 1);
    if (rows <= 0 || cols <= 0) return (24 << 16) | 80;
    return ((int64_t)rows << 16) | (uint16_t)cols;
}

static const char *function_key(int key) {
    switch (key) {
        case VK_F1: return "\033OP";
        case VK_F2: return "\033OQ";
        case VK_F3: return "\033OR";
        case VK_F4: return "\033OS";
        case VK_F5: return "\033[15~";
        case VK_F6: return "\033[17~";
        case VK_F7: return "\033[18~";
        case VK_F8: return "\033[19~";
        case VK_F9: return "\033[20~";
        case VK_F10: return "\033[21~";
        case VK_F11: return "\033[23~";
        case VK_F12: return "\033[24~";
        default: return NULL;
    }
}

static void log_key_event(const KEY_EVENT_RECORD *event) {
    const char *path = getenv("NOEDIT_KEYLOG");
    if (path == NULL) return;
    FILE *file = fopen(path, "a");
    if (file == NULL) return;
    fprintf(file, "down=%d vk=%u unicode=%u ctrl=%08x shift=%08x alt=%08x\n",
            event->bKeyDown ? 1 : 0, (unsigned)event->wVirtualKeyCode,
            (unsigned)event->uChar.UnicodeChar, (unsigned)event->dwControlKeyState,
            (unsigned)(event->dwControlKeyState & SHIFT_PRESSED),
            (unsigned)(event->dwControlKeyState & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED)));
    fclose(file);
}

static void append_key_event(const KEY_EVENT_RECORD *event) {
    log_key_event(event);
    if (!event->bKeyDown) return;
    int alt = (event->dwControlKeyState & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED)) != 0;
    int ctrl = (event->dwControlKeyState & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED)) != 0;
    int shift = (event->dwControlKeyState & SHIFT_PRESSED) != 0;
    /* ConPTY decodes CSI 1;5I / 1;6I into a tab key with Ctrl modifiers. */
    if (event->wVirtualKeyCode == VK_TAB && ctrl) {
        queue_text(shift ? "\033[1;6I" : "\033[1;5I");
        return;
    }
    if (alt) queue_byte(27);
    if (ctrl) {
        wchar_t value = event->uChar.UnicodeChar;
        if (value >= L'a' && value <= L'z') {
            queue_byte((char)(value - L'a' + 1));
            return;
        }
        if (value >= L'A' && value <= L'Z') {
            queue_byte((char)(value - L'A' + 1));
            return;
        }
        if (value >= 1 && value <= 26) {
            queue_byte((char)value);
            return;
        }
    }
    const char *sequence = function_key(event->wVirtualKeyCode);
    if (sequence != NULL) {
        queue_text(sequence);
        return;
    }
    switch (event->wVirtualKeyCode) {
        case VK_RETURN: queue_byte('\r'); return;
        case VK_TAB:
            if (event->dwControlKeyState & SHIFT_PRESSED) queue_text("\033[Z");
            else queue_byte('\t');
            return;
        case VK_BACK: queue_byte(0x7f); return;
        case VK_ESCAPE: queue_byte(27); return;
        case VK_LEFT: queue_text("\033[D"); return;
        case VK_RIGHT: queue_text("\033[C"); return;
        case VK_UP: queue_text("\033[A"); return;
        case VK_DOWN: queue_text("\033[B"); return;
        case VK_HOME: queue_text("\033[H"); return;
        case VK_END: queue_text("\033[F"); return;
        case VK_PRIOR: queue_text("\033[5~"); return;
        case VK_NEXT: queue_text("\033[6~"); return;
        case VK_INSERT: queue_text("\033[2~"); return;
        case VK_DELETE: queue_text("\033[3~"); return;
        default: break;
    }
    wchar_t value = event->uChar.UnicodeChar;
    if (value != 0) {
        char encoded[4];
        int count = noedit_utf8_encode((uint32_t)value, encoded);
        if (count > 0) queue_bytes(encoded, (size_t)count);
    }
}

static void append_mouse_event(const MOUSE_EVENT_RECORD *event) {
    DWORD flags = event->dwEventFlags;
    int button = -1;
    int release = 0;
    if (flags & MOUSE_WHEELED) button = ((int32_t)event->dwButtonState > 0) ? 64 : 65;
    else if (flags & MOUSE_HWHEELED) button = ((int32_t)event->dwButtonState > 0) ? 66 : 67;
    else if (flags & DOUBLE_CLICK) button = 0;
    else {
        DWORD state = event->dwButtonState;
        if (state & FROM_LEFT_1ST_BUTTON_PRESSED) button = 0;
        else if (state & FROM_LEFT_2ND_BUTTON_PRESSED) button = 1;
        else if (state & RIGHTMOST_BUTTON_PRESSED) button = 2;
        else if (state == 0) {
            button = 3;
            release = 1;
        }
    }
    if (button < 0) return;
    if ((flags & MOUSE_MOVED) && !release) button |= 32;
    DWORD mods = event->dwControlKeyState;
    if (mods & SHIFT_PRESSED) button |= 4;
    if (mods & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED)) button |= 8;
    if (mods & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED)) button |= 16;
    char sequence[64];
    int count = snprintf(sequence, sizeof(sequence), "\033[<%d;%d;%d%c", button,
                         (int)event->dwMousePosition.X + 1, (int)event->dwMousePosition.Y + 1,
                         release ? 'm' : 'M');
    if (count > 0 && (size_t)count < sizeof(sequence)) queue_bytes(sequence, (size_t)count);
}

static void read_console_events(void) {
    HANDLE input = GetStdHandle(STD_INPUT_HANDLE);
    DWORD available = 0;
    if (input == INVALID_HANDLE_VALUE || !GetNumberOfConsoleInputEvents(input, &available)) return;
    DWORD limit = available > 256 ? 256 : available;
    for (DWORD i = 0; i < limit && input_length < NOEDIT_INPUT_CAP - 128; i++) {
        INPUT_RECORD record;
        DWORD read = 0;
        if (!ReadConsoleInputW(input, &record, 1, &read) || read != 1) break;
        switch (record.EventType) {
            case KEY_EVENT: append_key_event(&record.Event.KeyEvent); break;
            case MOUSE_EVENT: append_mouse_event(&record.Event.MouseEvent); break;
            case WINDOW_BUFFER_SIZE_EVENT: pending_signal = 28; break;
            case FOCUS_EVENT:
                queue_text(record.Event.FocusEvent.bSetFocus ? "\033[I" : "\033[O");
                break;
            default: break;
        }
    }
}

int64_t noedit_read_input(int64_t fd, char *out, int64_t cap) {
    if (cap <= 0) return 0;
    HANDLE input = handle_from_fd(fd);
    if (input == INVALID_HANDLE_VALUE) return -1;
    if (input_length == 0) read_console_events();
    int64_t count = (int64_t)(input_length < (size_t)cap ? input_length : (size_t)cap);
    for (int64_t i = 0; i < count; i++) {
        out[i] = input_queue[input_head];
        input_head = (input_head + 1) % NOEDIT_INPUT_CAP;
    }
    input_length -= (size_t)count;
    if (input_length == 0) input_head = 0;
    return count;
}

int64_t noedit_poll(int64_t fd, int64_t timeout_ms) {
    ULONGLONG started = GetTickCount64();
    for (;;) {
        if (input_length > 0 || pending_signal != 0) {
            if (pending_signal != 0) {
                LONG signo = pending_signal;
                pending_signal = 0;
                return -(int64_t)signo;
            }
            return 1;
        }
        HANDLE input = handle_from_fd(fd);
        if (input == INVALID_HANDLE_VALUE) return -1;
        DWORD wait;
        if (timeout_ms < 0) {
            wait = INFINITE;
        } else {
            ULONGLONG elapsed = GetTickCount64() - started;
            wait = elapsed >= (ULONGLONG)timeout_ms ? 0 : (DWORD)((ULONGLONG)timeout_ms - elapsed);
        }
        DWORD result = WaitForSingleObject(input, wait);
        if (result == WAIT_OBJECT_0) {
            read_console_events();
            continue;
        }
        if (result == WAIT_TIMEOUT) return 0;
        return -1;
    }
}

int64_t noedit_signal_number(void) {
    return (int64_t)pending_signal;
}

int64_t noedit_sync_dir(const char *path) {
    (void)path;
    return -1;
}

static HANDLE create_temp_file(const wchar_t *directory, wchar_t *out, size_t cap) {
    for (int attempt = 0; attempt < 128; attempt++) {
        if (swprintf(out, cap, L"%ls\\.noedit-%lu-%lu.tmp", directory,
                     GetCurrentProcessId(), GetTickCount64() + (ULONG)attempt) < 0) return INVALID_HANDLE_VALUE;
        HANDLE handle = CreateFileW(out, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                                    FILE_ATTRIBUTE_NORMAL, NULL);
        if (handle != INVALID_HANDLE_VALUE) return handle;
        if (GetLastError() != ERROR_FILE_EXISTS && GetLastError() != ERROR_ALREADY_EXISTS) return INVALID_HANDLE_VALUE;
    }
    return INVALID_HANDLE_VALUE;
}

int64_t noedit_temp_create(const char *dir, const char *prefix, char *out, int64_t cap) {
    wchar_t *wide_dir = NULL;
    wchar_t *wide_prefix = NULL;
    if (!wide_from_utf8(dir, &wide_dir) || !wide_from_utf8(prefix, &wide_prefix) || cap <= 0) {
        free(wide_dir);
        free(wide_prefix);
        return -1;
    }
    size_t needed = wcslen(wide_dir) + wcslen(wide_prefix) + 32;
    wchar_t *temp = (wchar_t *)malloc(needed * sizeof(wchar_t));
    if (temp == NULL) {
        free(wide_dir);
        free(wide_prefix);
        return -1;
    }
    if (swprintf(temp, needed, L"%ls\\.%ls-XXXXXX", wide_dir, wide_prefix) < 0) {
        free(temp);
        free(wide_dir);
        free(wide_prefix);
        return -1;
    }
    HANDLE handle = create_temp_file(wide_dir, temp, needed);
    if (handle == INVALID_HANDLE_VALUE) {
        free(temp);
        free(wide_dir);
        free(wide_prefix);
        return -1;
    }
    char *utf8 = utf8_from_wide(temp);
    if (utf8 == NULL || strlen(utf8) >= (size_t)cap) {
        free(utf8);
        CloseHandle(handle);
        DeleteFileW(temp);
        free(temp);
        free(wide_dir);
        free(wide_prefix);
        return -1;
    }
    strcpy(out, utf8);
    free(utf8);
    int fd = _open_osfhandle((intptr_t)handle, _O_BINARY | _O_RDWR);
    free(temp);
    free(wide_dir);
    free(wide_prefix);
    return fd;
}

int64_t noedit_getpid(void) {
    return (int64_t)GetCurrentProcessId();
}

int64_t noedit_monotonic_ms(void) {
    return (int64_t)GetTickCount64();
}

int64_t noedit_write_all(int64_t fd, const char *data, int64_t length) {
    if (length == 0) return 0;
    HANDLE handle = handle_from_fd(fd);
    if (handle == INVALID_HANDLE_VALUE) return -1;
    int64_t units = noedit_utf8_to_utf16(data, length, NULL, 0);
    if (units < 0) return -1;
    DWORD mode = 0;
    if (!GetConsoleMode(handle, &mode)) {
        int64_t offset = 0;
        while (offset < length) {
            DWORD chunk = (DWORD)((length - offset) > 65536 ? 65536 : (length - offset));
            DWORD written = 0;
            if (!WriteFile(handle, data + offset, chunk, &written, NULL) || written == 0) return -1;
            offset += written;
        }
        return length;
    }
    uint16_t *wide = (uint16_t *)malloc((size_t)units * sizeof(uint16_t));
    if (wide == NULL) return -1;
    if (noedit_utf8_to_utf16(data, length, wide, units) != units) {
        free(wide);
        return -1;
    }
    int64_t offset = 0;
    while (offset < units) {
        DWORD chunk = (DWORD)((units - offset) > 32768 ? 32768 : (units - offset));
        DWORD written = 0;
        BOOL ok = WriteConsoleW(handle, wide + offset, chunk, &written, NULL);
        if (!ok || written == 0) {
            free(wide);
            return -1;
        }
        offset += written;
    }
    free(wide);
    return length;
}

int64_t noedit_isatty(int64_t fd) {
    HANDLE handle = handle_from_fd(fd);
    DWORD mode = 0;
    int ok = handle != INVALID_HANDLE_VALUE && GetConsoleMode(handle, &mode);
    return ok ? 1 : 0;
}

int64_t noedit_fsync(int64_t fd) {
    HANDLE handle = handle_from_fd(fd);
    return handle != INVALID_HANDLE_VALUE && FlushFileBuffers(handle) ? 0 : -1;
}

static int set_read_only(HANDLE handle, int read_only) {
    FILE_BASIC_INFO info;
    ZeroMemory(&info, sizeof(info));
    if (!GetFileInformationByHandleEx(handle, FileBasicInfo, &info, sizeof(info))) return 0;
    if (read_only) info.FileAttributes |= FILE_ATTRIBUTE_READONLY;
    else info.FileAttributes &= ~FILE_ATTRIBUTE_READONLY;
    return SetFileInformationByHandle(handle, FileBasicInfo, &info, sizeof(info)) != 0;
}

int64_t noedit_fchmod(int64_t fd, int64_t mode) {
    HANDLE handle = handle_from_fd(fd);
    if (handle == INVALID_HANDLE_VALUE) return -1;
    return set_read_only(handle, (mode & 0222) == 0) ? 0 : -1;
}

static int safe_wide_path(const char *path, wchar_t **out) {
    if (path == NULL || path[0] == '\0') return 0;
    int colons = 0;
    for (size_t i = 0; path[i] != '\0'; i++) {
        if (path[i] == ':') {
            colons++;
            if (!(i == 1 && ((path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z')))) return 0;
        }
    }
    if (colons > 1) return 0;
    return wide_from_utf8(path, out);
}

int64_t noedit_chmod(const char *path, int64_t mode) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    HANDLE handle = CreateFileW(wide, FILE_READ_ATTRIBUTES | FILE_WRITE_ATTRIBUTES,
                                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    free(wide);
    if (handle == INVALID_HANDLE_VALUE) return -1;
    int ok = set_read_only(handle, (mode & 0222) == 0);
    CloseHandle(handle);
    return ok ? 0 : -1;
}

int64_t noedit_unlink(const char *path) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    BOOL ok = DeleteFileW(wide);
    free(wide);
    return ok ? 0 : -1;
}

static int file_snapshot(const wchar_t *path, BY_HANDLE_FILE_INFORMATION *info) {
    HANDLE handle = CreateFileW(path, FILE_READ_ATTRIBUTES,
                                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (handle == INVALID_HANDLE_VALUE) return 0;
    BOOL ok = GetFileInformationByHandle(handle, info);
    CloseHandle(handle);
    return ok != 0;
}

static uint64_t filetime_value(const FILETIME *time) {
    return ((uint64_t)time->dwHighDateTime << 32) | time->dwLowDateTime;
}

static uint64_t identity_hash(const wchar_t *path) {
    HANDLE handle = CreateFileW(path, FILE_READ_ATTRIBUTES,
                                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (handle == INVALID_HANDLE_VALUE) return 0;
    FILE_ID_INFO id;
    ZeroMemory(&id, sizeof(id));
    uint64_t hash = UINT64_C(1469598103934665603);
    if (GetFileInformationByHandleEx(handle, FileIdInfo, &id, sizeof(id))) {
        const unsigned char *bytes = (const unsigned char *)id.FileId.Identifier;
        for (SIZE_T i = 0; i < sizeof(id.FileId.Identifier); i++) {
            hash ^= bytes[i];
            hash *= UINT64_C(1099511628211);
        }
    } else {
        BY_HANDLE_FILE_INFORMATION info;
        if (GetFileInformationByHandle(handle, &info)) {
            uint64_t value = ((uint64_t)info.nFileIndexHigh << 32) | info.nFileIndexLow;
            for (int i = 0; i < 8; i++) {
                hash ^= (unsigned char)(value >> (i * 8));
                hash *= UINT64_C(1099511628211);
            }
        }
    }
    CloseHandle(handle);
    return hash & UINT64_C(0x7fffffffffffffff);
}

int64_t noedit_stat_field(const char *path, int64_t field) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    BY_HANDLE_FILE_INFORMATION info;
    if (!file_snapshot(wide, &info)) {
        DWORD error = GetLastError();
        free(wide);
        return error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND ? -2 : -1;
    }
    free(wide);
    switch (field) {
        case 0: {
            DWORD mode = (info.dwFileAttributes & FILE_ATTRIBUTE_READONLY) ? 0444 : 0666;
            if (!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) mode |= 0100000;
            return (int64_t)mode;
        }
        case 1: return (int64_t)(((uint64_t)info.nFileSizeHigh << 32) | info.nFileSizeLow);
        case 2: return (int64_t)(filetime_value(&info.ftLastWriteTime) / 10000000ULL - 11644473600ULL);
        case 3: return (int64_t)((filetime_value(&info.ftLastWriteTime) % 10000000ULL) * 100ULL);
        case 4: {
            wchar_t *change_path = NULL;
            if (!safe_wide_path(path, &change_path)) return -1;
            HANDLE change_handle = CreateFileW(change_path, FILE_READ_ATTRIBUTES,
                                               FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                               NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
            free(change_path);
            if (change_handle == INVALID_HANDLE_VALUE) return -1;
            FILE_BASIC_INFO basic;
            BOOL ok = GetFileInformationByHandleEx(change_handle, FileBasicInfo, &basic, sizeof(basic));
            CloseHandle(change_handle);
            return ok ? (int64_t)((uint64_t)basic.ChangeTime.QuadPart / 10000000ULL - 11644473600ULL) : -1;
        }
        case 5: {
            wchar_t *change_path = NULL;
            if (!safe_wide_path(path, &change_path)) return -1;
            HANDLE change_handle = CreateFileW(change_path, FILE_READ_ATTRIBUTES,
                                               FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                               NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
            free(change_path);
            if (change_handle == INVALID_HANDLE_VALUE) return -1;
            FILE_BASIC_INFO basic;
            BOOL ok = GetFileInformationByHandleEx(change_handle, FileBasicInfo, &basic, sizeof(basic));
            CloseHandle(change_handle);
            return ok ? (int64_t)(((uint64_t)basic.ChangeTime.QuadPart % 10000000ULL) * 100ULL) : -1;
        }
        case 6: {
            wchar_t *identity_path = NULL;
            if (!safe_wide_path(path, &identity_path)) return -1;
            int64_t value = (int64_t)identity_hash(identity_path);
            free(identity_path);
            return value;
        }
        case 7: return (int64_t)info.dwVolumeSerialNumber;
        case 8: return (int64_t)info.nNumberOfLinks;
        case 9:
        case 10: return 0;
        default: return -1;
    }
}

int64_t noedit_hash_file(const char *path) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    HANDLE handle = CreateFileW(wide, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    free(wide);
    if (handle == INVALID_HANDLE_VALUE) return -1;
    BY_HANDLE_FILE_INFORMATION info;
    if (!GetFileInformationByHandle(handle, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
        CloseHandle(handle);
        return -1;
    }
    unsigned char buffer[65536];
    uint64_t hash = UINT64_C(1469598103934665603);
    for (;;) {
        DWORD count = 0;
        if (!ReadFile(handle, buffer, sizeof(buffer), &count, NULL)) {
            CloseHandle(handle);
            return -1;
        }
        if (count == 0) break;
        for (DWORD i = 0; i < count; i++) {
            hash ^= buffer[i];
            hash *= UINT64_C(1099511628211);
        }
    }
    CloseHandle(handle);
    return (int64_t)(hash & UINT64_C(0x7fffffffffffffff));
}

int64_t noedit_getenv(const char *name, char *out, int64_t cap) {
    wchar_t *wide_name = NULL;
    if (!wide_from_utf8(name, &wide_name) || cap <= 0) {
        free(wide_name);
        return -1;
    }
    DWORD needed = GetEnvironmentVariableW(wide_name, NULL, 0);
    if (needed == 0) {
        free(wide_name);
        return 0;
    }
    wchar_t *value = (wchar_t *)malloc((size_t)needed * sizeof(wchar_t));
    if (value == NULL) {
        free(wide_name);
        return -1;
    }
    DWORD read = GetEnvironmentVariableW(wide_name, value, needed);
    free(wide_name);
    if (read == 0 || read >= needed) {
        free(value);
        return -1;
    }
    char *utf8 = utf8_from_wide(value);
    free(value);
    if (utf8 == NULL) return -1;
    int64_t length = (int64_t)strlen(utf8);
    if (length >= cap) {
        free(utf8);
        return -1;
    }
    strcpy(out, utf8);
    free(utf8);
    return length;
}

static int regular_file_info(const wchar_t *path, BY_HANDLE_FILE_INFORMATION *info) {
    if (!file_snapshot(path, info)) return 0;
    if (info->dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_DEVICE | FILE_ATTRIBUTE_REPARSE_POINT)) return 0;
    return 1;
}

int64_t noedit_is_regular(const char *path) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return 0;
    BY_HANDLE_FILE_INFORMATION info;
    int result = regular_file_info(wide, &info);
    free(wide);
    return result;
}

int64_t noedit_load_file(const char *path, char *out, int64_t cap) {
    if (cap <= 0) return -3;
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    HANDLE handle = CreateFileW(wide, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    free(wide);
    if (handle == INVALID_HANDLE_VALUE) return -1;
    BY_HANDLE_FILE_INFORMATION info;
    if (!GetFileInformationByHandle(handle, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_DEVICE | FILE_ATTRIBUTE_REPARSE_POINT))) {
        CloseHandle(handle);
        return -2;
    }
    uint64_t size = ((uint64_t)info.nFileSizeHigh << 32) | info.nFileSizeLow;
    if (size > (uint64_t)cap) {
        CloseHandle(handle);
        return -3;
    }
    int64_t total = 0;
    while (total < cap) {
        DWORD count = 0;
        if (!ReadFile(handle, out + total, (DWORD)((cap - total) > 65536 ? 65536 : (cap - total)), &count, NULL)) {
            CloseHandle(handle);
            return -4;
        }
        if (count == 0) break;
        total += count;
        if ((uint64_t)total == size) break;
    }
    if ((uint64_t)total == size) {
        CloseHandle(handle);
        return total;
    }
    char extra;
    DWORD count = 0;
    BOOL ok = ReadFile(handle, &extra, 1, &count, NULL);
    CloseHandle(handle);
    if (!ok) return -4;
    return count > 0 ? -3 : total;
}

int64_t noedit_default_file_mode(void) {
    return 0666;
}

static wchar_t *final_path_for(const wchar_t *path) {
    HANDLE handle = CreateFileW(path, FILE_READ_ATTRIBUTES,
                                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (handle == INVALID_HANDLE_VALUE) return NULL;
    DWORD needed = GetFinalPathNameByHandleW(handle, NULL, 0, FILE_NAME_NORMALIZED);
    if (needed == 0) {
        CloseHandle(handle);
        return NULL;
    }
    wchar_t *result = (wchar_t *)malloc(((size_t)needed + 1) * sizeof(wchar_t));
    if (result == NULL) {
        CloseHandle(handle);
        return NULL;
    }
    DWORD written = GetFinalPathNameByHandleW(handle, result, needed + 1, FILE_NAME_NORMALIZED);
    CloseHandle(handle);
    if (written == 0 || written > needed) {
        free(result);
        return NULL;
    }
    return result;
}

static int same_snapshot(const BY_HANDLE_FILE_INFORMATION *a, const BY_HANDLE_FILE_INFORMATION *b) {
    return a->dwFileAttributes == b->dwFileAttributes &&
           a->ftLastWriteTime.dwLowDateTime == b->ftLastWriteTime.dwLowDateTime &&
           a->ftLastWriteTime.dwHighDateTime == b->ftLastWriteTime.dwHighDateTime &&
           a->ftCreationTime.dwLowDateTime == b->ftCreationTime.dwLowDateTime &&
           a->ftCreationTime.dwHighDateTime == b->ftCreationTime.dwHighDateTime &&
           a->nFileSizeHigh == b->nFileSizeHigh && a->nFileSizeLow == b->nFileSizeLow &&
           a->nFileIndexHigh == b->nFileIndexHigh && a->nFileIndexLow == b->nFileIndexLow &&
           a->dwVolumeSerialNumber == b->dwVolumeSerialNumber && a->nNumberOfLinks == b->nNumberOfLinks;
}

int64_t noedit_save_atomic(const char *path, const char *data, int64_t length, int64_t default_mode) {
    wchar_t *wide = NULL;
    if (!safe_wide_path(path, &wide)) return -1;
    BY_HANDLE_FILE_INFORMATION before;
    DWORD attributes = GetFileAttributesW(wide);
    int exists = attributes != INVALID_FILE_ATTRIBUTES;
    if (!exists) {
        DWORD error = GetLastError();
        if (error != ERROR_FILE_NOT_FOUND && error != ERROR_PATH_NOT_FOUND) {
            free(wide);
            return -1;
        }
    } else {
        if ((attributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_DEVICE | FILE_ATTRIBUTE_REPARSE_POINT)) ||
            !regular_file_info(wide, &before) || before.nNumberOfLinks != 1 ||
            (before.dwFileAttributes & FILE_ATTRIBUTE_READONLY)) {
            free(wide);
            return -2;
        }
    }
    wchar_t *target = exists ? final_path_for(wide) : NULL;
    if (exists && target == NULL) {
        free(wide);
        return -1;
    }
    if (target == NULL) {
        target = wide;
        wide = NULL;
    }
    wchar_t *slash = wcsrchr(target, L'\\');
    if (slash == NULL) slash = wcsrchr(target, L'/');
    size_t parent_length;
    if (slash == NULL) {
        parent_length = 1;
    } else {
        parent_length = (size_t)(slash - target);
        if (parent_length == 2 && target[1] == L':') parent_length++;
    }
    wchar_t *parent = (wchar_t *)malloc((parent_length + 1) * sizeof(wchar_t));
    size_t temp_cap = parent_length + 96;
    wchar_t *temp = (wchar_t *)malloc(temp_cap * sizeof(wchar_t));
    if (parent == NULL || temp == NULL) {
        free(parent);
        free(temp);
        free(target);
        free(wide);
        return -4;
    }
    if (slash == NULL) {
        parent[0] = L'.';
    } else {
        wmemcpy(parent, target, parent_length);
    }
    parent[parent_length] = L'\0';
    HANDLE handle = create_temp_file(parent, temp, temp_cap);
    free(parent);
    if (handle == INVALID_HANDLE_VALUE) {
        free(temp);
        free(target);
        free(wide);
        return -4;
    }
    int64_t offset = 0;
    while (offset < length) {
        DWORD chunk = (DWORD)((length - offset) > 65536 ? 65536 : (length - offset));
        DWORD written = 0;
        if (!WriteFile(handle, data + offset, chunk, &written, NULL) || written == 0) {
            CloseHandle(handle);
            DeleteFileW(temp);
            free(temp);
            free(target);
            free(wide);
            return -5;
        }
        offset += written;
    }
    if ((default_mode & 0222) == 0) set_read_only(handle, 1);
    if (!FlushFileBuffers(handle)) {
        CloseHandle(handle);
        DeleteFileW(temp);
        free(temp);
        free(target);
        free(wide);
        return -7;
    }
    if (!CloseHandle(handle)) {
        DeleteFileW(temp);
        free(temp);
        free(target);
        free(wide);
        return -8;
    }
    if (exists) {
        BY_HANDLE_FILE_INFORMATION after;
        if (!file_snapshot(wide != NULL ? wide : target, &after) || !same_snapshot(&before, &after)) {
            DeleteFileW(temp);
            free(temp);
            free(target);
            free(wide);
            return -11;
        }
    } else if (GetFileAttributesW(target) != INVALID_FILE_ATTRIBUTES) {
        DeleteFileW(temp);
        free(temp);
        free(target);
        free(wide);
        return -11;
    }
    BOOL replaced;
    if (exists) replaced = ReplaceFileW(target, temp, NULL, REPLACEFILE_WRITE_THROUGH, NULL, NULL);
    else replaced = MoveFileExW(temp, target, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (!replaced) {
        DWORD error = GetLastError();
        DeleteFileW(temp);
        free(temp);
        free(target);
        free(wide);
        return error == ERROR_ACCESS_DENIED ? -6 : -9;
    }
    free(temp);
    free(target);
    free(wide);
    return -10;
}

int64_t noedit_platform_id(void) {
    return NOEDIT_PLATFORM_WINDOWS;
}
