"""Hold a reversible Windows idle-sleep request while a benchmark process lives."""
import argparse
import ctypes
import os
from contextlib import contextmanager


@contextmanager
def prevent_idle_sleep():
    """Request idle wakefulness on this thread and release it on exit."""
    if os.name != "nt":
        raise OSError("The keep-awake option is supported only on Windows")
    function = ctypes.windll.kernel32.SetThreadExecutionState
    function.argtypes = (ctypes.c_uint,)
    function.restype = ctypes.c_uint
    if not function(0x80000001):
        raise OSError("Could not request the system to stay awake")
    try:
        yield
    finally:
        function(0x80000000)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    args = parser.parse_args()
    if os.name != "nt" or args.pid <= 0:
        raise ValueError("A Windows benchmark PID is required")
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    kernel.WaitForSingleObject.restype = ctypes.c_ulong
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(0x00100000, False, args.pid)  # SYNCHRONIZE
    if not handle:
        raise OSError("Could not open benchmark process for waiting")
    try:
        with prevent_idle_sleep():
            while kernel.WaitForSingleObject(handle, 30000) == 0x102:  # WAIT_TIMEOUT
                pass
    finally:
        kernel.CloseHandle(handle)


if __name__ == "__main__":
    main()
