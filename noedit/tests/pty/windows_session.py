"""Windows ConPTY backend using ctypes and no third-party packages."""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from session import TerminalSession

HANDLE = wintypes.HANDLE
DWORD = wintypes.DWORD
BOOL = wintypes.BOOL
SHORT = wintypes.SHORT
SIZE_T = ctypes.c_size_t


class COORD(ctypes.Structure):
    _fields_ = [("X", SHORT), ("Y", SHORT)]


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", BOOL)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("dwFlags", DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE),
        ("hStdError", HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("dwFlags", DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE),
        ("hStdError", HANDLE),
        ("lpAttributeList", ctypes.c_void_p),
    ]


class NESTED_STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("PageFaultCount", DWORD),
        ("PeakWorkingSetSize", SIZE_T),
        ("WorkingSetSize", SIZE_T),
        ("QuotaPeakPagedPoolUsage", SIZE_T),
        ("QuotaPagedPoolUsage", SIZE_T),
        ("QuotaPeakNonPagedPoolUsage", SIZE_T),
        ("QuotaNonPagedPoolUsage", SIZE_T),
        ("PagefileUsage", SIZE_T),
        ("PeakPagefileUsage", SIZE_T),
    ]


def _bind(name, argtypes, restype, *, dll="kernel32"):
    library = ctypes.WinDLL(dll, use_last_error=True)
    try:
        function = getattr(library, name)
    except AttributeError:
        if dll != "kernelbase":
            return _bind(name, argtypes, restype, dll="kernelbase")
        raise
    function.argtypes = argtypes
    function.restype = restype
    return function


CreatePipe = _bind("CreatePipe", [ctypes.POINTER(HANDLE), ctypes.POINTER(HANDLE), ctypes.POINTER(SECURITY_ATTRIBUTES), DWORD], BOOL)
SetHandleInformation = _bind("SetHandleInformation", [HANDLE, DWORD, DWORD], BOOL)
CreatePseudoConsole = _bind("CreatePseudoConsole", [COORD, HANDLE, HANDLE, DWORD, ctypes.POINTER(HANDLE)], ctypes.HRESULT)
ResizePseudoConsole = _bind("ResizePseudoConsole", [HANDLE, COORD], ctypes.HRESULT)
ClosePseudoConsole = _bind("ClosePseudoConsole", [HANDLE], None)
InitializeProcThreadAttributeList = _bind(
    "InitializeProcThreadAttributeList",
    [ctypes.c_void_p, DWORD, DWORD, ctypes.POINTER(SIZE_T)],
    BOOL,
)
UpdateProcThreadAttribute = _bind(
    "UpdateProcThreadAttribute",
    [ctypes.c_void_p, DWORD, ctypes.c_size_t, ctypes.c_void_p, SIZE_T, ctypes.c_void_p, ctypes.c_void_p],
    BOOL,
)
DeleteProcThreadAttributeList = _bind("DeleteProcThreadAttributeList", [ctypes.c_void_p], None)
CreateProcessW = _bind(
    "CreateProcessW",
    [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        BOOL,
        DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(STARTUPINFOEXW),
        ctypes.POINTER(PROCESS_INFORMATION),
    ],
    BOOL,
)
CloseHandle = _bind("CloseHandle", [HANDLE], BOOL)
GetExitCodeProcess = _bind("GetExitCodeProcess", [HANDLE, ctypes.POINTER(DWORD)], BOOL)
GetProcessMemoryInfo = _bind("GetProcessMemoryInfo", [HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), DWORD], BOOL)
WaitForSingleObject = _bind("WaitForSingleObject", [HANDLE, DWORD], DWORD)
TerminateProcess = _bind("TerminateProcess", [HANDLE, wintypes.UINT], BOOL)
PeekNamedPipe = _bind(
    "PeekNamedPipe",
    [HANDLE, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD), ctypes.POINTER(DWORD), ctypes.POINTER(DWORD)],
    BOOL,
)
ReadFile = _bind("ReadFile", [HANDLE, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD), ctypes.c_void_p], BOOL)
WriteFile = _bind("WriteFile", [HANDLE, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD), ctypes.c_void_p], BOOL)
AttachConsole = _bind("AttachConsole", [DWORD], BOOL)
FreeConsole = _bind("FreeConsole", [], BOOL)
GenerateConsoleCtrlEvent = _bind("GenerateConsoleCtrlEvent", [DWORD, DWORD], BOOL)

PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x20016
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
SetConsoleCtrlHandler = _bind("SetConsoleCtrlHandler", [ctypes.c_void_p, BOOL], BOOL)
STARTF_USESTDHANDLES = 0x00000100
HANDLE_FLAG_INHERIT = 0x00000001
STILL_ACTIVE = 259
WAIT_TIMEOUT = 258


def _check(result, operation):
    if not result:
        error = ctypes.get_last_error()
        raise ctypes.WinError(error)
    return result


def _check_hresult(result, operation):
    result = int(result)
    if result < 0:
        raise ctypes.WinError(result & 0xFFFFFFFF)
    return result


def _close(handle):
    if handle:
        CloseHandle(handle)


class WindowsSession(TerminalSession):
    def __init__(self, binary: Path, *args, env=None, rows=24, cols=80):
        super().__init__(binary, *args, env=env, rows=rows, cols=cols)
        self.pty = HANDLE()
        self.process = PROCESS_INFORMATION()
        self.input_write = HANDLE()
        self.output_read = HANDLE()
        self.attribute_buffer = None
        self.peak_rss_bytes = 0
        child_env = os.environ.copy()
        child_env["TERM"] = "xterm-256color"
        if env:
            child_env.update(env)
        security = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
        input_read = HANDLE()
        output_write = HANDLE()
        child_output = HANDLE()
        try:
            _check(CreatePipe(ctypes.byref(input_read), ctypes.byref(self.input_write), ctypes.byref(security), 0), "CreatePipe input")
            _check(CreatePipe(ctypes.byref(child_output), ctypes.byref(output_write), ctypes.byref(security), 0), "CreatePipe output")
            _check(SetHandleInformation(input_read, HANDLE_FLAG_INHERIT, 0), "protect ConPTY input")
            _check(SetHandleInformation(output_write, HANDLE_FLAG_INHERIT, 0), "protect ConPTY output")
            _check(SetHandleInformation(self.input_write, HANDLE_FLAG_INHERIT, 0), "protect parent input")
            _check(SetHandleInformation(child_output, HANDLE_FLAG_INHERIT, 0), "protect parent output")
            _check_hresult(CreatePseudoConsole(COORD(cols, rows), input_read, output_write, 0, ctypes.byref(self.pty)), "CreatePseudoConsole")

            size = SIZE_T()
            # The documented sizing call returns FALSE with
            # ERROR_INSUFFICIENT_BUFFER; that is success for this phase.
            InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
            if ctypes.get_last_error() != 122:
                raise ctypes.WinError(ctypes.get_last_error())
            self.attribute_buffer = ctypes.create_string_buffer(size.value)
            attributes = ctypes.c_void_p(ctypes.addressof(self.attribute_buffer))
            _check(InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)), "InitializeProcThreadAttributeList")
            _check(
                UpdateProcThreadAttribute(
                    attributes,
                    0,
                    PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                    ctypes.byref(self.pty),
                    ctypes.sizeof(self.pty),
                    None,
                    None,
                ),
                "UpdateProcThreadAttribute",
            )
            startup = STARTUPINFOEXW()
            startup.cb = ctypes.sizeof(startup)
            startup.dwFlags = STARTF_USESTDHANDLES
            startup.lpAttributeList = attributes.value
            environment = "\x00".join(f"{key}={value}" for key, value in sorted(child_env.items(), key=lambda item: item[0].upper())) + "\x00\x00"
            environment_buffer = ctypes.create_string_buffer(environment.encode("utf-16-le"))
            command = subprocess.list2cmdline([str(binary), *map(str, args)])
            print(
                "ConPTY diagnostic:",
                f"startup={ctypes.sizeof(startup)}",
                f"attributes={attributes.value:#x}",
                f"hpc={self.pty.value:#x}",
                f"environment-bytes={len(environment_buffer.raw)}",
                f"environment-entries={len(child_env)}",
                flush=True,
            )
            control_startup = STARTUPINFOW()
            control_startup.cb = ctypes.sizeof(control_startup)
            control_process = PROCESS_INFORMATION()
            control_command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(binary), "--version"]))
            ctypes.set_last_error(0)
            control_created = CreateProcessW(
                None,
                control_command,
                None,
                None,
                False,
                0,
                None,
                None,
                ctypes.cast(ctypes.byref(control_startup), ctypes.POINTER(STARTUPINFOEXW)),
                ctypes.byref(control_process),
            )
            print(
                f"ConPTY CreateProcessW plain-control: result={control_created}, "
                f"error={ctypes.get_last_error()}, startup={ctypes.sizeof(control_startup)}",
                flush=True,
            )
            if control_created:
                _close(control_process.hThread)
                _close(control_process.hProcess)

            nested = NESTED_STARTUPINFOEXW()
            nested.StartupInfo.cb = ctypes.sizeof(nested)
            nested.StartupInfo.dwFlags = STARTF_USESTDHANDLES
            nested.lpAttributeList = attributes.value
            nested_pointer = ctypes.cast(ctypes.byref(nested), ctypes.POINTER(STARTUPINFOEXW))
            launched = False
            variants = (
                ("current", None, True, environment_buffer, EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT, ctypes.byref(startup)),
                ("nested-structure", None, True, environment_buffer, EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT, nested_pointer),
                ("inherited-environment", None, True, None, EXTENDED_STARTUPINFO_PRESENT, nested_pointer),
                ("application-name", str(binary), True, None, EXTENDED_STARTUPINFO_PRESENT, nested_pointer),
                ("no-standard-handles", None, False, None, EXTENDED_STARTUPINFO_PRESENT, nested_pointer),
            )
            for label, application, standard_handles, environment_pointer, flags, startup_pointer in variants:
                startup.dwFlags = STARTF_USESTDHANDLES if standard_handles else 0
                nested.StartupInfo.dwFlags = startup.dwFlags
                command_buffer = ctypes.create_unicode_buffer(command)
                ctypes.set_last_error(0)
                created = CreateProcessW(
                    application,
                    command_buffer,
                    None,
                    None,
                    False,
                    flags,
                    environment_pointer,
                    None,
                    startup_pointer,
                    ctypes.byref(self.process),
                )
                error = ctypes.get_last_error()
                print(f"ConPTY CreateProcessW {label}: result={created}, error={error}", flush=True)
                if created:
                    launched = True
                    break
            if not launched:
                raise ctypes.WinError(ctypes.get_last_error())
            self.output_read = child_output
            child_output = HANDLE()
            # The pseudoconsole duplicates these ends during CreateProcess. Drop
            # the parent's copies only after the client is attached so channel
            # teardown remains observable through the retained read handle.
            _close(input_read)
            _close(output_write)
            input_read = HANDLE()
            output_write = HANDLE()
            DeleteProcThreadAttributeList(attributes)
            self.attribute_buffer = None
        except BaseException:
            for handle in (input_read, output_write, child_output, self.input_write, self.output_read, self.pty):
                _close(handle)
            if self.process.hProcess:
                TerminateProcess(self.process.hProcess, 1)
            _close(self.process.hThread)
            _close(self.process.hProcess)
            raise

    def read_for(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            available = DWORD()
            if not PeekNamedPipe(self.output_read, None, 0, None, ctypes.byref(available), None):
                return
            if available.value == 0:
                if self.poll() is not None:
                    return
                time.sleep(min(0.01, max(0, deadline - time.monotonic())))
                continue
            buffer = ctypes.create_string_buffer(min(available.value, 65536))
            read = DWORD()
            if not ReadFile(self.output_read, buffer, len(buffer), ctypes.byref(read), None):
                return
            if read.value == 0:
                return
            self.output.extend(buffer.raw[:read.value])

    def send(self, data) -> None:
        if isinstance(data, str):
            data = data.encode()
        view = memoryview(data)
        while view:
            written = DWORD()
            chunk = view[:4096]
            _check(WriteFile(self.input_write, chunk, len(chunk), ctypes.byref(written), None), "WriteFile")
            if written.value == 0:
                raise OSError("ConPTY input write returned zero")
            view = view[written.value:]

    def resize(self, rows: int, cols: int) -> None:
        _check_hresult(ResizePseudoConsole(self.pty, COORD(cols, rows)), "ResizePseudoConsole")

    def send_signal(self, signo: int) -> None:
        event = 0 if signo == 2 else 1 if signo == 15 else None
        if event is None:
            raise ValueError(f"unsupported Windows console signal: {signo}")
        FreeConsole()
        try:
            _check(AttachConsole(self.process.dwProcessId), "AttachConsole")
            _check(SetConsoleCtrlHandler(None, False), "SetConsoleCtrlHandler")
            _check(GenerateConsoleCtrlEvent(event, 0), "GenerateConsoleCtrlEvent")
        finally:
            FreeConsole()

    def poll(self):
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if GetProcessMemoryInfo(self.process.hProcess, ctypes.byref(counters), counters.cb):
            self.peak_rss_bytes = max(self.peak_rss_bytes, int(counters.PeakWorkingSetSize))
        code = DWORD()
        if not GetExitCodeProcess(self.process.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return None if code.value == STILL_ACTIVE else int(code.value)

    def wait(self, timeout: float = 3.0) -> int:
        result = WaitForSingleObject(self.process.hProcess, int(timeout * 1000))
        if result == WAIT_TIMEOUT:
            raise TimeoutError("editor did not exit")
        _check(result == 0, "WaitForSingleObject")
        code = self.poll()
        assert code is not None
        self.read_for(0.05)
        return code

    def kill(self) -> None:
        if self.poll() is None:
            _check(TerminateProcess(self.process.hProcess, 1), "TerminateProcess")
            WaitForSingleObject(self.process.hProcess, 2000)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.kill()
        finally:
            ClosePseudoConsole(self.pty)
            self.pty = HANDLE()
            for handle in (self.input_write, self.output_read, self.process.hThread, self.process.hProcess):
                _close(handle)
