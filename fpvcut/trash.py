"""Send a flight to the Recycle Bin, never delete it for good."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RECORD = 'removed.json'


def recycle(path):
    """Move a file to the Recycle Bin of the system. Raise when it stays in place."""
    path = Path(path)
    if os.name == 'nt':
        windows(path)
    else:
        if sys.platform == 'darwin':
            command = ['osascript', '-e', 'on run argv', '-e',
                       'tell application "Finder" to delete (POSIX file (item 1 of argv))', '-e', 'end run', str(path)]
        elif shutil.which('gio'):
            command = ['gio', 'trash', '--', str(path)]
        else:
            raise OSError('No recycle bin found on this computer. Delete the file in your file manager.')
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if path.exists():
        raise OSError(f'{path.name} could not be moved to the Recycle Bin. It may be open in another program.')


def windows(path):
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        # 32-bit Windows packs this structure. FPV Cut only comes in 64 bits.
        _fields_ = [('window', wintypes.HWND), ('action', wintypes.UINT), ('source', ctypes.c_void_p),
                    ('target', ctypes.c_void_p), ('flags', ctypes.c_uint16), ('aborted', wintypes.BOOL),
                    ('names', ctypes.c_void_p), ('title', wintypes.LPCWSTR)]
    # The list of files ends with two zeros.
    names = ctypes.create_unicode_buffer(str(path)+'\0')
    # Delete, allowing undo, without a question or an error box. Windows still
    # asks before it deletes for good what its Recycle Bin cannot hold.
    task = Operation(action=3, source=ctypes.addressof(names), flags=0x0040 | 0x0010 | 0x0400 | 0x0004 | 0x4000)
    call = ctypes.WinDLL('shell32').SHFileOperationW
    call.argtypes, call.restype = [ctypes.POINTER(Operation)], ctypes.c_int
    call(ctypes.byref(task))


def removed(folder):
    """Flights sent to the Recycle Bin from this project."""
    try:
        names = json.loads((folder/RECORD).read_text(encoding='utf-8'))
        return {n for n in names if isinstance(n, str)}
    except (OSError, ValueError, TypeError):
        return set()


def record(folder, name):
    """Remember it at once: the project may be closed without saving."""
    names = sorted(removed(folder) | {name})
    with tempfile.NamedTemporaryFile('w', dir=folder, delete=False, encoding='utf-8') as f:
        json.dump(names, f, ensure_ascii=False)
    os.replace(f.name, folder/RECORD)


def without(data, folder, media):
    """The project without what it marked in flights that were sent to the bin.

    A flight restored from the bin comes back with its moments.
    """
    gone = removed(folder)-{m['name'] for m in media}
    if gone and isinstance(data.get('clips'), list):
        return dict(data, clips=[c for c in data['clips'] if not (isinstance(c, dict) and c.get('name') in gone)])
    return data
