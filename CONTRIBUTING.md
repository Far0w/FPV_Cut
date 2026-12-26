# Working on FPV Cut

Report bugs in [Issues](https://github.com/Far0w/FPV_Cut/issues) with your OS, browser, FPV Cut version, video format and steps to reproduce. Try the built-in demos first. Remove personal paths and location data from logs. A project JSON can include absolute paths.

Run `python -m unittest discover -v` with FFmpeg on PATH. Check the sample edit and shorts demo after changes. Keep the originals untouched and test playback copies separately from final renders.

## Maintainer release checklist

1. Start on main and sync with `git pull --ff-only` after the initial publication.
2. Update the version and release notes in app.py, interface.html, README.md and CHANGELOG.md. Review `git status` and stage the intended files by name with `git add`. Inspect `git diff --cached`.
3. Run `python publish.py` or double-click **Publish-Windows.bat**. Confirm the file list for a new commit. The script runs tests, creates a release commit for staged edits and an annotated tag, then pushes both together. Sign in to GitHub if Git requests it.
4. If the connection fails, retry with the same clean checkout. Never overwrite an existing version. Check Actions and test a fresh download from [Tags](https://github.com/Far0w/FPV_Cut/tags).

The maintainer is still choosing a license. Please discuss contributions in an issue before submitting code.
