"""Optional per-user Windows .fpv registration. Run from the installed folder."""
import ctypes
from pathlib import Path
import sys

CLASS = 'FPVCut.Project'
ROOT = 'Software\\Classes\\'


def register():
    import winreg
    base = Path(__file__).resolve().parent.parent
    app, icon = base/'app.py', base/'assets'/'FPV-Cut.ico'
    if not app.is_file() or not icon.is_file():
        raise SystemExit('Extract the full FPV Cut folder first.')

    def write(path, value, name=''):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ROOT + path) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, '.fpv') as key:
            existing = winreg.QueryValueEx(key, '')[0]
    except FileNotFoundError:
        existing = ''
    if existing and existing != CLASS:
        print('Current .fpv handler:', existing)
        if input('Register FPV Cut for this user instead? [y/N] ').strip().lower()!='y':
            return
    write(CLASS, 'FPV Cut project')
    write(CLASS + r'\DefaultIcon', f'"{icon}",0')
    write(CLASS + r'\shell\open\command', f'"{sys.executable}" "{app}" --open-fpv --load "%1"')
    write('.fpv', CLASS)
    write(r'.fpv\OpenWithProgids', '', CLASS)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    print('Registered FPV Cut for .fpv files. Run this again if you move the folder.')


if __name__ == '__main__':
    if sys.platform != 'win32':
        raise SystemExit('This optional installer is for Windows only.')
    register()
