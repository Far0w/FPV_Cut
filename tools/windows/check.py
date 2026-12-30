"""Drive the installed Windows application like a user would.

Runs on GitHub's Windows machine after the installer. It installs FPV Cut,
opens a project by its file, exports shorts, closes the window with unsaved
changes, and checks that nothing is left running. Screenshots go to dist/check.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

from PIL import ImageGrab
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT/'fpvcut'))
import app      # noqa: E402
import recent   # noqa: E402

SHOTS = ROOT/'dist'/'check'
EXE = Path(os.environ['LOCALAPPDATA'])/'Programs'/'FPV Cut'/'FPV Cut.exe'
user32 = ctypes.windll.user32
user32.SetProcessDPIAware()


def step(text):
    print('-', text, flush=True)


def wait(what, test, seconds=60):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        found = test()
        if found:
            return found
        time.sleep(.25)
    shot('failure')
    raise AssertionError('Timed out: '+what)


def shot(name):
    ImageGrab.grab().save(SHOTS/(name+'.png'))


def running(name):
    out = subprocess.run(['tasklist', '/fi', f'imagename eq {name}', '/fo', 'csv', '/nh'],
                         capture_output=True, text=True).stdout
    return out.lower().count(f'"{name.lower()}"')


def windows(part):
    found = []
    kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def look(handle, _):
        text = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(ctypes.c_void_p(handle), text, 300)
        if user32.IsWindowVisible(ctypes.c_void_p(handle)) and part in text.value:
            found.append((handle, text.value))
        return True
    user32.EnumWindows(kind(look), None)
    return found


def close(handle):
    user32.PostMessageW(ctypes.c_void_p(handle), 0x10, None, None)   # WM_CLOSE


def caches():
    return list(Path(tempfile.gettempdir()).glob('fpv-cut-*'))


def page_of(play):
    def attach():
        try:
            return play.chromium.connect_over_cdp('http://127.0.0.1:9333')
        except Exception:
            return None
    browser = wait('the window', attach)
    context = browser.contexts[0]
    page = context.pages[0] if context.pages else context.wait_for_event('page')
    page.wait_for_url(lambda url: '127.0.0.1' in url)
    page.set_default_timeout(120000)
    return page


def make_project(folder):
    """A small project beside its own copy of the demo footage."""
    server = type('Server', (), dict(cache=tempfile.mkdtemp(dir=folder), projects={}))()
    shutil.copytree(ROOT/'demos'/'shorts-demo', folder/'footage')
    shutil.copyfile(folder/'footage'/'motion.mp4', folder/'footage'/'useless flight é.mp4')
    app.register(server, folder/'footage')
    project = next(iter(server.projects.values()))
    state = dict(mode='adaptive', music='timing.m4a', reviews={},
                 clips=[dict(name='motion.mp4', t=t, rating=5, label=f'Move {i}', before=2, after=2)
                        for i, t in enumerate((3, 16, 29, 42), 1)],
                 beats=[dict(t=t, rating=r) for t, r in [(2, 5), (8, 5), (14, 2), (20, 2)]],
                 shortOptions=dict(count=2, duration=8))
    project.document = app.Document.create(folder, 'Vol d’été', project, state, app.VERSION)
    recent.remember(project.document.path)
    return project.document.path


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    setup = next((ROOT/'dist').glob('FPV-Cut-Setup-*.exe'))
    step(f'Install {setup.name}, {setup.stat().st_size/1e6:.0f} MB')
    subprocess.run([str(setup), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'], check=True, timeout=300)
    assert EXE.is_file()
    menu = Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/FPV Cut.lnk'
    assert menu.is_file(), 'No Start menu entry'
    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r'FPVCut.Project\shell\open\command') as key:
        assert str(EXE) in winreg.QueryValueEx(key, '')[0]

    # Python and FFmpeg must not be needed.
    os.environ['PATH'] = os.pathsep.join(p for p in os.environ['PATH'].split(os.pathsep)
                                         if 'python' not in p.lower() and 'ffmpeg' not in p.lower()
                                         and 'chocolatey' not in p.lower())
    os.environ['FPVCUT_DEBUG_PORT'] = '9333'
    folder = Path(tempfile.mkdtemp(prefix='check-')).resolve()
    project = make_project(folder)
    with sync_playwright() as play:
        step('Start from the Start menu')
        begin = time.monotonic()
        os.startfile(menu)
        page = page_of(play)
        page.wait_for_selector('#recentList button')
        print(f'  ready after {time.monotonic()-begin:.1f} s')
        time.sleep(2)
        shot('1-start')
        step('Native folder dialog')
        page.click('#startFolder')
        dialogs = wait('the folder dialog', lambda: [
            h for h in [user32.GetForegroundWindow()] if h and user32.GetWindow(h, 4)], 30)
        time.sleep(1.5)
        shot('2-folder-dialog')
        close(dialogs[0])
        page.wait_for_function(
                               "document.getElementById('status').textContent.includes('cancelled')")
        step('Browse the library')
        page.click('#openLibrary')
        page.wait_for_selector('.card img')
        page.wait_for_function("document.querySelector('.card img').naturalWidth>0")
        assert page.locator('.card').count() == 4, page.locator('.card').count()
        time.sleep(1)
        shot('2b-library')
        page.locator('.cardOpen').first.click()
        page.wait_for_function("document.getElementById('playVideo').readyState>=2")
        page.wait_for_selector('#sheetFacts dd')
        time.sleep(1)
        shot('2c-sheet')
        page.click('#playClose')
        step('Add places and correct a date')
        page.once('dialog', lambda dialog: dialog.accept())
        page.click('#showFlights')
        page.locator('.pick').first.click()
        page.fill('#bulkPlaceName', 'Forêt, Copenhague')
        page.click('#bulkPlace button:not([type])')
        page.wait_for_function("document.querySelector('.card').textContent.includes('Forêt · Copenhague')")
        page.fill('#bulkDayValue', '2026-08-14')
        page.click('#bulkDaySet')
        page.wait_for_function("document.getElementById('status').textContent.includes('dated')")
        dated = [time.strftime('%Y-%m-%d', time.localtime(p.stat().st_mtime)) for p in (folder/'footage').glob('*.mp4')]
        assert dated == ['2026-08-14']*2, dated
        time.sleep(1)
        shot('2d-selection')
        step('Mark a session without a project')
        page.locator('#sessionList button').nth(1).click()
        page.click('#sessionSort')
        page.wait_for_selector('#editor:not([hidden])')
        page.wait_for_function("document.getElementById('source').readyState>=2")
        page.evaluate("source.currentTime=22")
        page.wait_for_function("!source.seeking")
        page.click('#mark')
        page.wait_for_function('!dirty')
        shot('2e-session')
        page.click('#goHome')
        page.click('#showMoments')
        page.wait_for_function("document.querySelectorAll('.card').length===5")
        step('Choose moments for a new edit')
        page.locator('#sessionList button').nth(0).click()
        page.locator('.card').nth(0).hover()
        page.keyboard.press('k')
        page.locator('.card').nth(1).hover()
        page.keyboard.press('f')
        page.wait_for_function("document.getElementById('basketCount').textContent.startsWith('1 key moment · 1 filler')")
        page.wait_for_selector('.energyTag')
        time.sleep(1)
        shot('2f-choice')
        page.click('#basketGo')
        page.wait_for_selector('#setup:not([hidden])')
        page.wait_for_function("state.clips.length===2")
        shot('2g-new-edit')
        page.evaluate("dirty=false")
        page.click('#goHome')
        page.wait_for_selector('#doors')
        step('Close without question when nothing changed')
        close(windows('FPV Cut')[0][0])
        wait('the end of FPV Cut', lambda: not running('FPV Cut.exe'))
        assert not caches(), caches()

        step('Open a project by its file')
        begin = time.monotonic()
        os.startfile(project)
        page = page_of(play)
        page.wait_for_selector('#shortWorkspace:not([hidden])')
        print(f'  ready after {time.monotonic()-begin:.1f} s')
        wait('the window title', lambda: windows('Vol d’été'))
        page.click('#goMoments')
        page.wait_for_function("document.getElementById('source').readyState>=2")
        page.evaluate("document.getElementById('source').muted=true;document.getElementById('source').play()")
        page.wait_for_function("document.getElementById('source').currentTime>.5")
        time.sleep(1)
        shot('3-project')
        step('Text drawn for the real pixels of the screen')
        for name in ('GetWindowDpiAwarenessContext', 'GetAwarenessFromDpiAwarenessContext'):
            getattr(user32, name).argtypes = [ctypes.c_void_p]
        user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        context = user32.GetWindowDpiAwarenessContext(windows('Vol d’été')[0][0])
        assert user32.GetAwarenessFromDpiAwarenessContext(context) == 2, 'The window is not sharp on every screen'

        step('Rate a moment')
        page.click('#goTags')
        page.wait_for_selector('#energyLevels button')
        time.sleep(1)
        shot('3b-identify')
        step('Go home and come back')
        page.click('#goHome')
        page.wait_for_selector('#recentList img')
        page.click('#recentList button')
        page.wait_for_selector('#shortWorkspace:not([hidden])')

        step('Build and export two shorts')
        page.click('#goEdit')
        page.click('#toShorts')
        page.click('#buildShorts')
        page.wait_for_selector('#shortResults:not([hidden])', timeout=300000)
        step('Review: each shot stops at its end, a verdict plays the next one')
        page.click('#shortsToReview')
        page.wait_for_selector('#judgeStage.holding', timeout=120000)
        first = page.inner_text('#judgeTitle')
        assert page.evaluate("document.getElementById('judgeVideo').paused")
        shot('4a-review')
        step('Shift the shot: it plays again, 0.2 s later in its flight')
        begin = page.evaluate('batch.plans[0].segments[0][1]')
        page.keyboard.press('l')
        page.keyboard.press('l')
        started = time.monotonic()
        page.wait_for_function("begin=>batch.plans[0].segments[0][1]!==begin&&!document.getElementById('judgeVideo').paused", arg=begin)
        print(f'  plays again after {time.monotonic()-started:.1f} s')
        assert page.evaluate('batch.plans[0].segments[0][1]') == begin+6
        page.wait_for_selector('#judgeStage.holding', timeout=120000)
        shot('4a-shifted')
        page.keyboard.press('3')
        page.wait_for_function("title=>document.getElementById('judgeTitle').innerText!==title", arg=first)
        page.wait_for_selector('#judgeStage.holding', timeout=120000)
        assert page.evaluate("state.review.verdicts.map(v=>v.v).join()") == '3'
        page.click('#goEffects')
        page.wait_for_selector('#effectsWork:not([hidden])')
        time.sleep(1)
        shot('4b-effects')
        page.click('#goRender')
        page.wait_for_selector('#shorts:enabled')
        page.click('#shorts')
        wait('FFmpeg', lambda: [n for n in ('ffmpeg-win-x86_64-v9.0.2.exe',) if running(n)], 60)
        step('Closing during an export asks first')
        close(windows('Vol d’été')[0][0])
        page.wait_for_selector('#closeDialog[open]')
        shot('4-closing-while-busy')
        page.click('#closeStay')
        page.wait_for_function("document.getElementById('shortMessage').textContent.includes('.mp4')", timeout=600000)
        files = list((project.parent/'Shorts').glob('*.mp4'))
        assert len(files) == 2, files
        time.sleep(1)
        page.wait_for_function("document.querySelectorAll('#ownExportList .card').length===2")
        shot('5-exported')
        step('Watch an export and see all edits')
        page.click('#goHome')
        page.wait_for_timeout(500)
        if page.evaluate("document.getElementById('closeDialog').open"):
            page.click('#closeSave')
        page.click('#allExports')
        page.locator('.film .cardOpen').first.click()
        page.wait_for_function("document.getElementById('exportVideo').readyState>=2")
        time.sleep(1)
        shot('5b-export')
        page.click('#exportClose')
        page.click('#showEdits')
        page.wait_for_function("document.getElementById('pages').textContent.includes('2 exports')")
        time.sleep(1)
        shot('5c-edits')
        page.locator('#pages .cardOpen').first.click()
        page.wait_for_selector('#shortWorkspace:not([hidden])')

        step('Move a flight to the Recycle Bin')
        useless = folder/'footage'/'useless flight é.mp4'
        page.click('#goMoments')
        page.select_option('#files', label=page.evaluate("[...files.options].find(o=>o.text.includes('useless')).text"))
        page.wait_for_function("document.getElementById('source').readyState>=2")
        page.once('dialog', lambda dialog: dialog.accept())
        page.click('#deleteFlight')
        page.wait_for_function("document.getElementById('status').textContent.includes('Recycle Bin.')")
        assert not useless.exists()
        binned = subprocess.run(['powershell', '-NoProfile', '-Command',
                                 '(New-Object -ComObject Shell.Application).Namespace(10).Items() | ForEach-Object { $_.Path }'],
                                capture_output=True, text=True).stdout
        assert '.mp4' in binned, 'Not in the Recycle Bin: '+binned
        page.wait_for_function("document.getElementById('source').readyState>=2")

        step('Save and close')
        page.click('#goMoments')
        page.evaluate('mark()')
        if page.evaluate("document.getElementById('momentDialog').open"):
            page.click('#applyMoment')
        assert page.evaluate('dirty')
        wait('the unsaved mark in the title', lambda: windows('●'))
        close(windows('Vol d’été')[0][0])
        page.wait_for_selector('#closeDialog[open]')
        shot('6-unsaved')
        page.click('#closeSave')
        wait('the end of FPV Cut', lambda: not running('FPV Cut.exe'))
        saved = json.loads(project.read_text(encoding='utf-8'))
        assert len(saved['clips']) == 5, len(saved['clips'])
        assert not caches(), caches()

        step('Ask for the footage only when its folder is gone')
        (folder/'footage').rename(folder/'moved')
        os.startfile(project)
        box = wait('the question', lambda: user32.FindWindowW('#32770', 'FPV Cut'))
        time.sleep(1)
        shot('7-footage-gone')
        close(box)
        page = page_of(play)
        page.wait_for_selector('#recentList button')
        (folder/'moved').rename(folder/'footage')
        page.click('#recentList button')
        page.wait_for_selector('#shortWorkspace:not([hidden])')
        page.click('#goSetup')
        page.wait_for_selector('#changeSource:enabled')
        shot('8-setup')
        close(windows('Vol d’été')[0][0])
        wait('the end of FPV Cut', lambda: not running('FPV Cut.exe'))

        step('An export stops with the program, even when it is killed')
        os.startfile(project)
        page = page_of(play)
        page.wait_for_selector('#shortWorkspace:not([hidden])')
        page.click('#goEdit')
        page.wait_for_selector('#render', state='attached')
        page.wait_for_function('cutPlan&&cutPlan.frames&&!cutPlan.error', timeout=300000)
        # Export although the auto cuts are not reviewed.
        page.on('dialog', lambda dialog: dialog.accept())
        page.evaluate("void render(false)")
        name = 'ffmpeg-win-x86_64-v9.0.2.exe'
        wait('FFmpeg', lambda: running(name), 60)
        subprocess.run(['taskkill', '/f', '/im', 'FPV Cut.exe'], check=True, capture_output=True)
        wait('the end of FFmpeg', lambda: not running(name), 15)
        assert caches()
        step('The next start removes what was left')
        os.startfile(menu)
        page = page_of(play)
        page.wait_for_selector('#recentList button')
        assert len(caches()) == 1, caches()
        close(windows('FPV Cut')[0][0])
        wait('the end of FPV Cut', lambda: not running('FPV Cut.exe'))

    step('Uninstall')
    subprocess.run([str(EXE.parent/'unins000.exe'), '/VERYSILENT', '/SUPPRESSMSGBOXES'], check=True, timeout=120)
    wait('the uninstaller', lambda: not EXE.exists(), 30)
    assert project.is_file()
    backup = next((Path(os.environ['USERPROFILE'])/'Documents'/'FPV Cut Backup').glob('library.db'))
    assert backup.stat().st_size
    print('All good.')


if __name__ == '__main__':
    try:
        main()
    finally:
        journal = Path(os.environ['LOCALAPPDATA'])/'FPV Cut'/'fpv-cut.log'
        if journal.is_file():
            print(journal.read_text(encoding='utf-8', errors='replace')[-4000:])
