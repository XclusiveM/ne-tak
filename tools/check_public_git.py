"""Check the public Git index or every commit added to a public release."""

import argparse
from functools import partial
import os
from pathlib import Path
import re
import subprocess

from stage_pages import PUBLIC_FILES, ROOT


ALLOWED = frozenset(PUBLIC_FILES) | {
    ".gitignore",
    ".github/workflows/pages.yml",
    ".github/workflows/public-check.yml",
    "README.md",
    "tools/check_public_git.py",
    "tools/stage_pages.py",
}
SENSITIVE = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    rb"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    rb"|\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b"
    rb"|\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{24,}\b"
    rb"|https?://[^/\s@]+:[^/\s@]+@"
    rb"|/Users/[A-Za-z0-9._-]+/|/Volumes/(?:AI_BACKUP|HOME_VAULT)/",
    re.IGNORECASE,
)


def git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
    return subprocess.check_output(["git", *args], cwd=root, env=env)


def check_entries(run_git, entries, label, *, index=False):
    paths = set()
    for entry in filter(None, entries.split(b"\0")):
        metadata, raw_path = entry.split(b"\t", 1)
        mode, second, third = metadata.split()
        path = os.fsdecode(raw_path)
        oid = second if index else third
        stage_ok = third == b"0" if index else second == b"blob"
        if path not in ALLOWED or mode != b"100644" or not stage_ok:
            raise ValueError(f"{label}: disallowed path, mode or index stage: {path!r}")
        if SENSITIVE.search(run_git("cat-file", "blob", oid.decode("ascii"))):
            raise ValueError(f"{label}: sensitive content signature in {path!r}")
        paths.add(path)
    missing = ALLOWED - paths
    if missing:
        raise ValueError(f"{label}: missing required paths: {', '.join(sorted(missing))}")


def check_history(run_git, base, head):
    for revision in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("Commit checks require full Git commit IDs.")
        run_git("cat-file", "-e", revision + "^{commit}")
    run_git("merge-base", "--is-ancestor", base, head)
    commits = run_git("rev-list", "--reverse", f"{base}..{head}").decode("ascii").splitlines()
    if not commits:
        raise ValueError("Expected at least one new public commit.")
    for commit in commits:
        if SENSITIVE.search(run_git("cat-file", "commit", commit)):
            raise ValueError(f"Sensitive signature in commit metadata: {commit}")
        check_entries(run_git, run_git("ls-tree", "-rz", commit), commit)
    print(f"Checked {len(commits)} new public commit(s).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT, help="checkout to verify")
    parser.add_argument("--base", help="full ID of the trusted public base")
    parser.add_argument("--head", help="full ID of the public candidate")
    args = parser.parse_args()
    if bool(args.base) != bool(args.head):
        parser.error("use --base and --head together")
    run_git = partial(git, args.repo.resolve())
    try:
        if args.base:
            check_history(run_git, args.base, args.head)
        check_entries(run_git, run_git("ls-files", "--stage", "-z"), "Git index", index=True)
    except (ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Public Git check failed. {error}\n")
    print("Public Git index matches the allowlist and content checks.")


if __name__ == "__main__":
    main()
