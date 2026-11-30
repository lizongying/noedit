/* Temporary native ConPTY probe to compare against the ctypes backend. */
#define UNICODE
#define _UNICODE
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#ifndef PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE
#define PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE ProcThreadAttributeValue(22, FALSE, TRUE, FALSE)
#endif
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    HANDLE input_read = NULL, input_write = NULL;
    HANDLE output_read = NULL, output_write = NULL;
    HPCON pty = NULL;
    if (!CreatePipe(&input_read, &input_write, NULL, 0) ||
        !CreatePipe(&output_read, &output_write, NULL, 0)) {
        fprintf(stderr, "CreatePipe failed: %lu\n", GetLastError());
        return 1;
    }
    HRESULT hr = CreatePseudoConsole((COORD){80, 24}, input_read, output_write, 0, &pty);
    if (FAILED(hr)) {
        fprintf(stderr, "CreatePseudoConsole failed: 0x%08lx\n", (unsigned long)hr);
        return 1;
    }

    STARTUPINFOEXW startup = {0};
    startup.StartupInfo.cb = sizeof(startup);
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 1, 0, &size);
    startup.lpAttributeList = (LPPROC_THREAD_ATTRIBUTE_LIST)malloc(size);
    if (!startup.lpAttributeList ||
        !InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &size)) {
        fprintf(stderr, "InitializeProcThreadAttributeList failed: %lu\n", GetLastError());
        return 1;
    }
    if (!UpdateProcThreadAttribute(startup.lpAttributeList, 0,
            PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, pty, sizeof(pty), NULL, NULL)) {
        fprintf(stderr, "UpdateProcThreadAttribute failed: %lu\n", GetLastError());
        return 1;
    }

    const char *exe = getenv("PROBE_BINARY");
    wchar_t wide_exe[MAX_PATH] = {0};
    wchar_t command[4096] = {0};
    if (exe != NULL) {
        MultiByteToWideChar(CP_UTF8, 0, exe, -1, wide_exe, MAX_PATH);
        swprintf(command, 4096, L"%s --version", wide_exe);
    } else {
        wcscpy(command, L"cmd.exe /d /c echo NATIVE_PROBE_OK");
    }
    PROCESS_INFORMATION process = {0};
    BOOL created = CreateProcessW(NULL, command, NULL, NULL, FALSE,
        EXTENDED_STARTUPINFO_PRESENT, NULL, NULL, &startup.StartupInfo, &process);
    fprintf(stderr, "native CreateProcessW: result=%d error=%lu size=%llu hpc=%p\n",
            created, GetLastError(), (unsigned long long)sizeof(startup), (void *)pty);
    if (created) {
        DWORD wait = WaitForSingleObject(process.hProcess, 3000);
        DWORD code = 1;
        GetExitCodeProcess(process.hProcess, &code);
        fprintf(stderr, "native child: wait=%lu exit=%lu\n", wait, code);

        char marker[MAX_PATH];
        GetEnvironmentVariableA("TEMP", marker, sizeof(marker));
        strcat_s(marker, sizeof(marker), "\\conpty_probe_marker.txt");
        FILE *f = fopen(marker, "r");
        fprintf(stderr, "native marker file: %s\n", f ? "PRESENT" : "MISSING");
        if (f) {
            char line[256] = {0};
            fgets(line, sizeof(line), f);
            fprintf(stderr, "native marker content: %s", line);
            fclose(f);
            remove(marker);
        }

        char buffer[4096];
        DWORD available = 0;
        PeekNamedPipe(output_read, NULL, 0, NULL, &available, NULL);
        fprintf(stderr, "native ConPTY bytes available=%lu\n", available);
        if (available > 0) {
            DWORD read = 0;
            ReadFile(output_read, buffer, sizeof(buffer) - 1, &read, NULL);
            buffer[read] = '\0';
            fprintf(stderr, "native ConPTY output: %s\n", buffer);
        }
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
    }
    DeleteProcThreadAttributeList(startup.lpAttributeList);
    free(startup.lpAttributeList);
    ClosePseudoConsole(pty);
    CloseHandle(input_write);
    CloseHandle(output_read);
    return created ? 0 : 1;
}
