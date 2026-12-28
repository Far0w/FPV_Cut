"""FPV Cut as a Windows application: its own window around the same editor.

The window shows the local page with WebView2, which comes with Windows 11 and
Edge. Only this file needs pywebview, so app.py still runs without packages.
"""
import argparse
import ctypes
import html
import logging
import os
import sys
import threading
from pathlib import Path

import app
import processes

DATA = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.fpv-cut')/'FPV Cut'
NAME = 'FPV Cut'
RUNTIME = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'
OK, YES = 1, 6
WARNING, ERROR = 0x30, 0x10
log = logging.getLogger('fpvcut')


def message(text, style=ERROR, handle=0):
    """A native message box. Works before and after the window exists."""
    return ctypes.windll.user32.MessageBoxW(handle, text, NAME, style | 0x10000)   # MB_SETFOREGROUND


def sharp():
    """Draw text for the real pixels of each screen.

    Without this, Windows enlarges a picture of the window as soon as a screen
    is set above 100 %, and every letter looks blurred. It must come before the
    first window.
    """
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if user32.SetProcessDpiAwarenessContext(-4):    # Each screen its own, version 2
            return
    except AttributeError:
        pass    # Before Windows 10, 1703
    user32.SetProcessDPIAware()


class Desktop:
    """What the page tells the window, and what the window asks the page."""

    def __init__(self, window):
        self.window = window
        self.dirty = self.busy = self.leave = False

    def update(self, data):
        self.dirty, self.busy = bool(data.get('dirty')), bool(data.get('busy'))
        if data.get('quit'):
            self.leave = True
            # The page still waits for its answer: close from another thread.
            threading.Timer(.05, self.window.destroy).start()
        elif isinstance(data.get('title'), str):
            self.window.set_title(data['title'][:200])

    def closing(self):
        """Return False to keep the window open."""
        if self.leave or not (self.dirty or self.busy):
            return True
        # This runs on the thread that draws the window. Never wait here.
        threading.Thread(target=self.ask, daemon=True).start()
        return False

    def ask(self):
        try:
            if self.window.evaluate_js("typeof askClose==='function'&&askClose()"):
                return
        except Exception:
            log.exception('The page did not answer')
        if self.confirm('Close FPV Cut? Changes that are not saved will be lost.', WARNING | 4) == YES:
            self.leave = True
            self.window.destroy()

    def confirm(self, text, style):
        self.window.events.shown.wait(20)
        native = getattr(self.window, 'native', None)
        return message(text, style, native.Handle.ToInt64() if native else 0)

    def pick(self, kind, initial):
        from webview import FileDialog
        self.window.events.shown.wait(20)
        if kind == 'moved':
            if self.confirm(initial, WARNING | 1) != OK:
                return ''
            initial = ''
        if initial and not Path(initial).is_dir():
            initial = ''
        if kind == 'music':
            found = self.window.create_file_dialog(
                FileDialog.OPEN, directory=initial,
                file_types=('Music ('+';'.join('*'+end for end in sorted(app.AUDIO))+')', 'All files (*.*)'))
        elif kind == 'load':
            found = self.window.create_file_dialog(
                FileDialog.OPEN, directory=initial,
                file_types=('FPV Cut projects (*.fpv;*.json)', 'All files (*.*)'))
        else:
            found = self.window.create_file_dialog(FileDialog.FOLDER, directory=initial)
        if not found:
            return ''
        return found if isinstance(found, str) else found[0]


def splash(name):
    return ('<body style="margin:0;height:100vh;display:grid;place-content:center;background:#090a0a;'
            'color:#f7c408;font:16px Consolas,monospace">Opening '+html.escape(name)+'…</body>')


def open_project(server, desktop, path):
    """Load a double-clicked project once the window is there."""
    window, target = desktop.window, f'/{server.token}/'
    try:
        target = app.open_document(server, path, path.parent) or target
    except Exception as exc:
        log.exception('Cannot open %s', path)
        desktop.confirm(f'Cannot open {path.name}.\n\n{exc}', ERROR)
    window.load_url(f'http://{server.address}{target}')


def run(project=None):
    import webview
    from webview.platforms import winforms
    if not winforms.is_chromium:
        if message('FPV Cut needs Microsoft Edge WebView2, a free part of Windows that is missing here.'
                   '\n\nOpen its download page?', WARNING | 4) == YES:
            os.startfile(RUNTIME)
        return
    webview.settings['ALLOW_DOWNLOADS'] = True
    if os.environ.get('FPVCUT_DEBUG_PORT'):     # For the automatic checks.
        webview.settings['REMOTE_DEBUGGING_PORT'] = int(os.environ['FPVCUT_DEBUG_PORT'])
    with app.serving() as server:
        content = (dict(html=splash(project.stem)) if project else
                   dict(url=f'http://{server.address}/{server.token}/'))
        window = webview.create_window(NAME, **content, width=1440, height=900, min_size=(960, 640),
                                       maximized=True, background_color='#090A0A',
                                       text_select=True, zoomable=True)
        desktop = server.desktop = Desktop(window)
        window.events.closing += desktop.closing
        app.window_picker = desktop.pick
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            webview.start(open_project if project else None, (server, desktop, project) if project else None,
                          gui='edgechromium', private_mode=False, storage_path=str(DATA/'WebView2'))
        finally:
            processes.stop()
            server.shutdown()


def main():
    sharp()
    DATA.mkdir(parents=True, exist_ok=True)
    journal = open(DATA/'fpv-cut.log', 'w', encoding='utf-8', buffering=1)
    if sys.stdout is None or sys.stderr is None:
        # A windowed program has no console. Keep what it would have said.
        sys.stdout = sys.stderr = journal
    logging.basicConfig(stream=journal, level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')
    log.info('FPV Cut %s', app.VERSION)
    # The installer looks for this name before it replaces the files.
    main.mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'FPVCut-running')
    parser = argparse.ArgumentParser()
    parser.add_argument('project', nargs='?')
    args = parser.parse_args()
    try:
        run(Path(args.project).resolve() if args.project else None)
    except Exception as exc:
        log.exception('FPV Cut stopped')
        message(f'FPV Cut cannot start.\n\n{exc}\n\nDetails: {DATA/"fpv-cut.log"}')
        sys.exit(1)


if __name__ == '__main__':
    main()
