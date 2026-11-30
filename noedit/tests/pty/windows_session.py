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
    # Must mirror the Windows SDK layout exactly. Omitted fields shift dwFlags
    # and the standard handles, which makes CreateProcessW fail with ERROR_INVALID_PARAMETER.
    _fields_ = [
        ("cb", DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", DWORD),
        ("dwY", DWORD),
        ("dwXSize", DWORD),
        ("dwYSize", DWORD),
        ("dwXCountChars", DWORD),
        ("dwYCountChars", DWORD),
        ("dwFillAttribute", DWORD),
        ("dwFlags", DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE),
        ("hStdError", HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = STARTUPINFOW._fields_ + [("lpAttributeList", ctypes.c_void_p)]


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
        self.conpty_input = HANDLE()
        self.conpty_output = HANDLE()
        self.attribute_buffer = None
        self.peak_rss_bytes = 0
        child_env = os.environ.copy()
        child_env["TERM"] = "xterm-256color"
        child_env["NOEDIT_DIAG"] = "1"
        if env:
            child_env.update(env)
        security = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
        input_read = self.conpty_input
        output_write = self.conpty_output
        child_output = HANDLE()
        try:
            _check(CreatePipe(ctypes.byref(input_read), ctypes.byref(self.input_write), ctypes.byref(security), 0), "CreatePipe input")
            _check(CreatePipe(ctypes.byref(child_output), ctypes.byref(output_write), ctypes.byref(security), 0), "CreatePipe output")
            # The ConPTY ends stay inheritable and must remain open for the
            # lifetime of the pseudoconsole; only the parent-facing ends are hidden.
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
                    self.pty.value,
                    ctypes.sizeof(self.pty),
                    None,
                    None,
                ),
                "UpdateProcThreadAttribute",
            )
            startup = STARTUPINFOEXW()
            startup.cb = ctypes.sizeof(startup)
            # ConPTY connects the client's standard handles itself. Setting
            # STARTF_USESTDHANDLES here would require valid hStd* handles.
            startup.lpAttributeList = attributes.value
            print(
                f"ConPTY attr: hpc={self.pty.value:#x} list={attributes.value:#x} "
                f"cb={startup.cb} size={size.value} attrbytes={self.attribute_buffer.raw[:56].hex()} " \
                f"expect_hpc={self.pty.value:016x}",
                flush=True,
            )
            environment = "\x00".join(f"{key}={value}" for key, value in sorted(child_env.items(), key=lambda item: item[0].upper())) + "\x00\x00"
            environment_buffer = ctypes.create_string_buffer(environment.encode("utf-16-le"))
            command = subprocess.list2cmdline([str(binary), *map(str, args)])
            command_buffer = ctypes.create_unicode_buffer(command)
            _check(
                CreateProcessW(
                    None,
                    command_buffer,
                    None,
                    None,
                    False,
                    EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
                    environment_buffer,
                    None,
                    ctypes.byref(startup),
                    ctypes.byref(self.process),
                ),
                "CreateProcessW",
            )
            FreeConsole()
            ctypes.set_last_error(0)
            attached = AttachConsole(self.process.dwProcessId)
            print(f"ConPTY attach: pid={self.process.dwProcessId} attached={attached} err={ctypes.get_last_error()}", flush=True)
            FreeConsole()
            self.output_read = child_output
            child_output = HANDLE()
            DeleteProcThreadAttributeList(attributes)
            self.attribute_buffer = None
            self.read_for(2.5)
            print(
                f"ConPTY diagnostic: pid={self.process.dwProcessId}, exit={self.poll()}, "
                f"output={bytes(self.output[:800])!r}",
                flush=True,
            )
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
            for handle in (
                self.input_write,
                self.output_read,
                self.conpty_input,
                self.conpty_output,
                self.process.hThread,
                self.process.hProcess,
            ):
                _close(handle)
