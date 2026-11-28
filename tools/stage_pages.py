"""Stage the GitHub Pages artifact in a new directory."""

import argparse
import stat
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FILES = ("index.html", ".nojekyll")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--verify-index", action="store_true",
                        help="require artifact bytes to match the checked Git index")
    args = parser.parse_args()

    try:
        payload = {}
        for name in PUBLIC_FILES:
            source = ROOT / name
            metadata = source.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                parser.error(f"{name}: expected a regular file without links")
            payload[name] = source.read_bytes()
            if args.verify_index:
                staged = subprocess.check_output(["git", "show", f":{name}"], cwd=ROOT)
                if payload[name] != staged:
                    parser.error(f"{name}: worktree bytes differ from the Git index")

        args.output.mkdir()
        for name, data in payload.items():
            with (args.output / name).open("xb") as target:
                target.write(data)
        if {path.name for path in args.output.iterdir()} != set(PUBLIC_FILES):
            parser.error("Pages artifact differs from the allowlist")
    except (OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Pages staging failed: {error}\n")

    print(f"Staged {', '.join(PUBLIC_FILES)} in {args.output}")


if __name__ == "__main__":
    main()
