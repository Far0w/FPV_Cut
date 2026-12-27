"""Publish the reviewed index, or retry a previously tagged release."""
import os
import re
import subprocess
import sys
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def main():
    os.chdir(Path(__file__).resolve().parent.parent)
    require(git("branch", "--show-current") == "main", "Switch to main first.")
    require(git("remote", "get-url", "--push", "origin") ==
            "https://github.com/Far0w/FPV_Cut.git", "Check origin first.")
    require(not git("diff", "--name-only"), "Review and stage outstanding edits first.")
    require(not git("ls-files", "--others", "--exclude-standard"), "Review untracked files first.")
    version = re.search(r"""^VERSION = ['"]([0-9]+\.[0-9]+\.[0-9]+(?:-[\w.-]+)?)['"]""",
                        Path("fpvcut/app.py").read_text(encoding="utf-8"), re.M).group(1)
    tag = "v" + version
    for name in ("README.md", "fpvcut/web/interface.html", "CHANGELOG.md"):
        require(version in Path(name).read_text(encoding="utf-8"), "Update " + name)
    staged = git("diff", "--cached", "--name-only")
    exists = git("tag", "--list", tag)
    if exists:
        require(not staged and git("rev-list", "-1", tag) == git("rev-parse", "HEAD"),
                "Version already tagged. Bump VERSION first.")
    if staged:
        print(staged)
        require(input("Commit these files and publish " + tag + " to GitHub? [y/N] ").lower() == "y",
                "Cancelled.")
    subprocess.run([sys.executable, "-m", "unittest", "discover"], check=True)
    require(not git("status", "--porcelain") or (staged and not git("diff", "--name-only")),
            "Check changes after tests.")
    if staged:
        git("commit", "-m", "Release FPV Cut " + tag)
    if not exists:
        git("tag", "-a", tag, "-m", "FPV Cut " + tag)
    ref = "refs/tags/" + tag
    git("push", "--atomic", "-u", "origin", "main", ref)
    remote = dict(line.split()[::-1] for line in git("ls-remote", "origin", "refs/heads/main", ref).splitlines())
    require(remote.get("refs/heads/main") == git("rev-parse", "HEAD") and
            remote.get(ref) == git("rev-parse", ref), "Check the remote before retrying.")
    print("Verified on GitHub:", tag)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("Publication incomplete. Check the error above. Local commits and tags are preserved.")
