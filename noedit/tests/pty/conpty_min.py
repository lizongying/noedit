"""Minimal ctypes ConPTY reproduction, mirroring the native C probe."""
import ctypes
import sys
from ctypes import wintypes

HANDLE = ctypes.c_void_p
DWORD = wintypes.DWORD
BOOL = wintypes.BOOL
SIZE_T = ctypes.c_size_t


class COORD(ctypes.Structure):
    _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR), ("dwX", DWORD), ("dwY", DWORD),
        ("dwXSize", DWORD), ("dwYSize", DWORD), ("dwXCountChars", DWORD),
        ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD), ("dwFlags", DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", HANDLE), ("hStdOutput", HANDLE), ("hStdError", HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = STARTUPINFOW._fields_ + [("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE),
                ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


def bind(name, argtypes, restype):
    fn = getattr(ctypes.WinDLL("kernel32", use_last_error=True), name)
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


CreatePipe = bind("CreatePipe", [ctypes.POINTER(HANDLE), ctypes.POINTER(HANDLE), ctypes.c_void_p, DWORD], BOOL)
CreatePseudoConsole = bind("CreatePseudoConsole", [COORD, HANDLE, HANDLE, DWORD, ctypes.POINTER(HANDLE)], ctypes.HRESULT)
InitializeProcThreadAttributeList = bind("InitializeProcThreadAttributeList", [ctypes.c_void_p, DWORD, DWORD, ctypes.POINTER(SIZE_T)], BOOL)
UpdateProcThreadAttribute = bind("UpdateProcThreadAttribute", [ctypes.c_void_p, DWORD, ctypes.c_size_t, ctypes.c_void_p, SIZE_T, ctypes.c_void_p, ctypes.c_void_p], BOOL)
CreateProcessW = bind("CreateProcessW", [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, BOOL, DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW), ctypes.POINTER(PROCESS_INFORMATION)], BOOL)
PeekNamedPipe = bind("PeekNamedPipe", [HANDLE, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD), ctypes.POINTER(DWORD), ctypes.POINTER(DWORD)], BOOL)
ReadFile = bind("ReadFile", [HANDLE, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD), ctypes.c_void_p], BOOL)
WaitForSingleObject = bind("WaitForSingleObject", [HANDLE, DWORD], DWORD)
GetExitCodeProcess = bind("GetExitCodeProcess", [HANDLE, ctypes.POINTER(DWORD)], BOOL)
CloseHandle = bind("CloseHandle", [HANDLE], BOOL)

input_read, input_write, output_read, output_write = HANDLE(), HANDLE(), HANDLE(), HANDLE()
assert CreatePipe(ctypes.byref(input_read), ctypes.byref(input_write), None, 0)
assert CreatePipe(ctypes.byref(output_read), ctypes.byref(output_write), None, 0)
pty = HANDLE()
hr = CreatePseudoConsole(COORD(80, 24), input_read, output_write, 0, ctypes.byref(pty))
print("min CreatePseudoConsole hr=", hex(hr & 0xFFFFFFFF), "pty=", hex(pty.value), flush=True)

size = SIZE_T()
InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
buf = ctypes.create_string_buffer(size.value)
attrs = ctypes.c_void_p(ctypes.addressof(buf))
assert InitializeProcThreadAttributeList(attrs, 1, 0, ctypes.byref(size))
assert UpdateProcThreadAttribute(attrs, 0, 0x20016, pty.value, ctypes.sizeof(pty), None, None)

startup = STARTUPINFOEXW()
startup.cb = ctypes.sizeof(startup)
startup.lpAttributeList = attrs.value
cmd = ctypes.create_unicode_buffer("cmd.exe /d /c echo MIN_CTYPES_OK")
proc = PROCESS_INFORMATION()
ok = CreateProcessW(None, cmd, None, None, False, 0x00080000, None, None,
                    ctypes.byref(startup), ctypes.byref(proc))
print("min CreateProcessW ok=", ok, "err=", ctypes.get_last_error(), "cb=", startup.cb, flush=True)
if ok:
    WaitForSingleObject(proc.hProcess, 3000)
    code = DWORD()
    GetExitCodeProcess(proc.hProcess, ctypes.byref(code))
    print("min child exit=", code.value, flush=True)
    avail = DWORD()
    PeekNamedPipe(output_read, None, 0, None, ctypes.byref(avail), None)
    print("min ConPTY available=", avail.value, flush=True)
    if avail.value:
        data = ctypes.create_string_buffer(avail.value)
        read = DWORD()
        ReadFile(output_read, data, avail.value, ctypes.byref(read), None)
        print("min ConPTY output=", data.raw[:read.value], flush=True)
