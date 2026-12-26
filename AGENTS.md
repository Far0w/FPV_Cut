# FPV Cut releases

Work in this checkout. Keep raw footage, personal projects, exports, credentials and caches out of Git.
For every completed version requested by the maintainer, update VERSION in app.py, README.md, the interface.html changelog and CHANGELOG.md. Review the diff, stage only intended files, test the affected demo and run python publish.py on main. This tests, commits staged changes, tags and pushes to Far0w/FPV_Cut. Verify remote hashes and report failures. Never force push or move existing tags. Planning notes alone are not releases.
