# Working on FPV Cut

Report bugs in [Issues](https://github.com/Far0w/FPV_Cut/issues) with your OS, browser, FPV Cut version, video format and steps to reproduce. Try the built-in demos first. Remove personal paths and location data from logs. A project JSON can include absolute paths.

Run `python -m unittest discover -v` with FFmpeg on PATH. Check the sample edit and shorts demo after changes. Keep the originals untouched and test playback copies separately from final renders.

## Where things are

| Folder | Contents |
| --- | --- |
| Main folder | What you double-click to start, `app.py` for the terminal, and the documents |
| `fpvcut` | The program: planning, motion analysis and rendering in Python |
| `fpvcut/web` | The interface shown in the browser |
| `demos` | Sample projects opened from the start screen |
| `tests` | Automatic checks |
| `docs` | Pilot’s guide, roadmap and backlog |
| `assets` | FPV Cut icon, and the VT323 font of the shorts with its Open Font License |
| `tools` | Release script for the maintainer |
| `tools/windows` | Recipe, installer and automatic check of the Windows application |

## Windows application

`fpvcut/desktop.py` opens the same editor in a WebView2 window. Try it without building: `py -3 -m pip install pywebview imageio-ffmpeg`, then `py -3 fpvcut/desktop.py`.

`tools\windows\build.bat` makes `dist\FPV-Cut-Setup-x-y-z.exe` with PyInstaller and Inno Setup 6. The **Windows application** workflow does the same on GitHub for each push, then installs the result and runs `tools/windows/check.py`: open a project, export, close and uninstall. Download the installer and screenshots from the run.

## Maintainer release checklist

1. Start on main and sync with `git pull --ff-only` after the initial publication.
2. Update the version and release notes in fpvcut/app.py, fpvcut/web/interface.html, README.md and CHANGELOG.md. Review `git status` and stage the intended files by name with `git add`. Inspect `git diff --cached`.
3. Run `python tools/publish.py` or double-click **tools/Publish-Windows.bat**. Confirm the file list for a new commit. The script runs tests, creates a release commit for staged edits and an annotated tag, then pushes both together. Sign in to GitHub if Git requests it.
4. If the connection fails, retry with the same clean checkout. Never overwrite an existing version. Check Actions and test a fresh download from [Tags](https://github.com/Far0w/FPV_Cut/tags).

The maintainer is still choosing a license. Please discuss contributions in an issue before submitting code.
