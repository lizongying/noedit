#define _WIN32_WINNT 0x0A00
#define UNICODE
#define _UNICODE
#define NOMINMAX
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE
#define PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE ProcThreadAttributeValue(22, FALSE, TRUE, FALSE)
#endif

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
    CloseHandle(input_read);
    CloseHandle(output_write);

    STARTUPINFOEXW startup = {0};
    startup.StartupInfo.cb = sizeof(startup);
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 1, 0, &size);
    startup.lpAttributeList = malloc(size);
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

    wchar_t command[] = L"cmd.exe /d /c exit 0";
    PROCESS_INFORMATION process = {0};
    BOOL created = CreateProcessW(NULL, command, NULL, NULL, FALSE,
        EXTENDED_STARTUPINFO_PRESENT, NULL, NULL, &startup.StartupInfo, &process);
    DWORD error = GetLastError();
    printf("C ConPTY CreateProcessW: result=%d error=%lu startup=%llu\n",
        created, error, (unsigned long long)sizeof(startup));
    if (created) {
        WaitForSingleObject(process.hProcess, 5000);
        DWORD code = 1;
        GetExitCodeProcess(process.hProcess, &code);
        printf("C ConPTY child exit: %lu\n", code);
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
