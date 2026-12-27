# PyInstaller recipe of the Windows application. See build.bat.
import re
from pathlib import Path
from PyInstaller.utils.win32 import versioninfo as v

ROOT = Path(SPECPATH).parent.parent
VERSION = re.search(r"^VERSION = '([\d.]+)", (ROOT/'fpvcut'/'app.py').read_text(encoding='utf-8'), re.M)[1]
numbers = tuple(map(int, VERSION.split('.')))+(0,)
details = v.VSVersionInfo(
    ffi=v.FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[v.StringFileInfo([v.StringTable('040904B0', [
              v.StringStruct('FileDescription', 'FPV Cut'), v.StringStruct('ProductName', 'FPV Cut'),
              v.StringStruct('FileVersion', VERSION), v.StringStruct('ProductVersion', VERSION)])]),
          v.VarFileInfo([v.VarStruct('Translation', [1033, 1200])])])

a = Analysis([str(ROOT/'fpvcut'/'desktop.py')], pathex=[str(ROOT/'fpvcut')],
             datas=[(str(ROOT/'fpvcut'/'web'), 'fpvcut/web'), (str(ROOT/'demos'), 'demos'),
                    (str(ROOT/'assets'), 'assets'), (str(ROOT/'tools'/'windows'/'THIRD-PARTY.txt'), '.')],
             hiddenimports=['webview.platforms.winforms', 'webview.platforms.edgechromium'],
             excludes=['tkinter', 'unittest', 'pydoc'])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name='FPV Cut', console=False, upx=False,
          icon=str(ROOT/'assets'/'FPV-Cut.ico'), version=details)
COLLECT(exe, a.binaries, a.datas, name='FPV Cut', upx=False)
