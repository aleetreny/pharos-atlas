"""Build a web-only Git tree from committed main. Push only with --push."""

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = "refs/heads/gh-pages"
PUBLIC = {
    "icons",
    "favicon.ico",
    "index.html",
    ".nojekyll",
    "css",
    "js",
    "fonts",
    "data",
}


def git(*args, env=None, content=None):
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, env=env, input=content, text=True
    ).strip()


def tree_for(commit):
    local = ROOT / "_local"
    local.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=local) as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git("read-tree", f"{commit}:web", env=env)
        paths = git("ls-files", env=env).splitlines()
        remove = [p for p in paths if p.split("/")[0] not in PUBLIC]
        if remove:
            git("update-index", "--force-remove", "--", *remove, env=env)
        tree = git("write-tree", env=env)
    entries = git("ls-tree", "-r", "-l", tree).splitlines()
    for entry in entries:
        meta, path = entry.split("\t", 1)
        mode, typ, _, size = meta.split()
        if mode != "100644" or typ != "blob" or int(size) > 5_000_000:
            raise ValueError(entry)
        if path != ".nojekyll" and not (
            path.endswith((".woff2", ".json", ".css", ".js", ".bin", ".html", ".txt"))
            or path
            in {
                "favicon.ico",
                "icons/beacon.svg",
                "icons/beacon.png",
                "icons/apple-touch-icon.png",
                "icons/pinned.svg",
            }
            or path in {"data/licenses/COPYINGv3", "data/licenses/COPYING.LESSERv3"}
        ):
            raise ValueError(path)
    if set(git("ls-tree", "--name-only", tree).splitlines()) != PUBLIC:
        raise ValueError("Incomplete site")
    print(f"Static tree {tree} ({len(entries)} files)")
    return tree


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--push", action="store_true")
    args = parser.parse_args()
    commit = git("rev-parse", "refs/heads/main")
    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain", "--", "web"):
        raise SystemExit("Commit web changes on main first.")
    tree = tree_for(commit)
    if not args.push:
        return
    if git("ls-remote", "origin", "refs/heads/main").split()[0] != commit:
        raise SystemExit("Push main before deploying.")
    previous = git("ls-remote", "origin", BRANCH)
    parent = []
    if previous:
        sha = previous.split()[0]
        git("fetch", "origin", BRANCH)
        if git("rev-parse", f"{sha}^{{tree}}") == tree:
            print(f"Already published in {sha}")
            return
        parent = ["-p", sha]
    page = git(
        "commit-tree", tree, *parent, content=f"Publish Pharos Atlas from {commit}\n"
    )
    print(git("push", "origin", f"{page}:{BRANCH}"))
    print(f"Published {page}")


if __name__ == "__main__":
    main()
