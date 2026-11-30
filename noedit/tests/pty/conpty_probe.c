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

    wchar_t command[] = L"cmd.exe /d /c echo NATIVE_PROBE_OK & ver";
    PROCESS_INFORMATION process = {0};
    BOOL created = CreateProcessW(NULL, command, NULL, NULL, FALSE,
        EXTENDED_STARTUPINFO_PRESENT, NULL, NULL, &startup.StartupInfo, &process);
    fprintf(stderr, "native CreateProcessW: result=%d error=%lu size=%llu hpc=%p\n",
            created, GetLastError(), (unsigned long long)sizeof(startup), (void *)pty);
    if (created) {
        char buffer[4096];
        DWORD available = 0;
        for (int i = 0; i < 50; i++) {
            Sleep(20);
            if (!PeekNamedPipe(output_read, NULL, 0, NULL, &available, NULL) || available == 0) continue;
            DWORD read = 0;
            ReadFile(output_read, buffer, sizeof(buffer) - 1, &read, NULL);
            buffer[read] = '\0';
            fprintf(stderr, "native ConPTY output: %s\n", buffer);
            break;
        }
        WaitForSingleObject(process.hProcess, 2000);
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
