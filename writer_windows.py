"""Terminate a document worker and its children when the Windows panel exits."""
import ctypes
from ctypes import wintypes as w
from contextlib import contextmanager


class Limits(ctypes.Structure):
    _fields_ = [('process_time',ctypes.c_int64),('job_time',ctypes.c_int64),('flags',w.DWORD),
                ('min_working_set',ctypes.c_size_t),('max_working_set',ctypes.c_size_t),
                ('active_processes',w.DWORD),('affinity',ctypes.c_size_t),('priority',w.DWORD),
                ('scheduling',w.DWORD)]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [('basic',Limits),('io_counters',ctypes.c_uint64*6),
                ('memory_limits_and_peaks',ctypes.c_size_t*4)]


@contextmanager
def lifetime(proc):
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes, create.restype = [w.LPVOID,w.LPCWSTR], w.HANDLE
    assign = kernel.AssignProcessToJobObject
    assign.argtypes = [w.HANDLE,w.HANDLE]
    configure = kernel.SetInformationJobObject
    configure.argtypes = [w.HANDLE,ctypes.c_int,w.LPVOID,w.DWORD]
    close = kernel.CloseHandle
    close.argtypes = [w.HANDLE]
    handle = create(None,None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not configure(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)) or not assign(handle,int(proc._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        yield
    finally:
        close(handle)
