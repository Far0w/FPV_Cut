"""Start FFmpeg without a console window, and never leave it behind.

On Windows every FFmpeg belongs to a job that ends with FPV Cut, even when
the program is killed. A long export would otherwise go on, unseen.
"""
import ctypes
import os
import subprocess
import threading

FLAGS = {'creationflags': 0x08000000} if os.name == 'nt' else {}   # CREATE_NO_WINDOW
LOCK = threading.Lock()
job = None
stopped = False
running = set()


def new_job():
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [('times', ctypes.c_int64*2), ('flags', wintypes.DWORD),
                    ('sets', ctypes.c_size_t*2), ('active', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD*2)]

    class Limits(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', ctypes.c_uint64*6), ('memory', ctypes.c_size_t*4)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    handle = kernel.CreateJobObjectW(None, None)
    limits = Limits()
    limits.basic.flags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not handle or not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    return kernel, handle


def start(command, background=False, **options):
    """Start FFmpeg. In the background it only takes the time nobody else needs."""
    global job
    # The lock closes the gap between starting FFmpeg and stop().
    with LOCK:
        if stopped:
            raise ValueError('FPV Cut is closing.')
        if os.name == 'nt' and job is None:
            job = new_job()
        flags = dict(FLAGS)
        if background and os.name == 'nt':
            flags['creationflags'] |= 0x40   # IDLE_PRIORITY_CLASS
        proc = subprocess.Popen(command, **flags, **options)
        if background and os.name != 'nt':
            try:
                os.setpriority(os.PRIO_PROCESS, proc.pid, 19)
            except OSError:
                pass
        for old in [p for p in running if p.returncode is not None]:
            running.remove(old)
        running.add(proc)
        if job:
            # A process that already ended cannot join, and does not need to.
            job[0].AssignProcessToJobObject(job[1], int(proc._handle))
        return proc


def run(command, capture_output=False, **options):
    if capture_output:
        options.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with start(command, **options) as proc:
        out, err = proc.communicate()
        return subprocess.CompletedProcess(command, proc.returncode, out, err)


def release(path):
    """End every FFmpeg that reads a file, so Windows lets go of it."""
    with LOCK:
        readers = [p for p in running if p.returncode is None and any(str(path) in str(a) for a in p.args)]
    for proc in readers:
        try:
            proc.kill()
        except OSError:
            pass  # It has just ended.
    for proc in readers:
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            pass


def stop():
    """End every FFmpeg now, and refuse new ones."""
    global stopped
    with LOCK:
        stopped = True
        if job:
            job[0].TerminateJobObject(job[1], 1)
