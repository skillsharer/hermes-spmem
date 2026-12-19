"""Apply a version-pinned local Desktop patch without staging changes."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

REVISION = "59ddb5483fa01671593b8ecaf3583566c0d1aa0a"
TARGETS = {
    "apps/desktop/src/app/settings/memory/memory-layers.test.tsx",
    "apps/desktop/src/app/settings/memory/memory-layers.tsx",
    "apps/desktop/src/types/hermes.ts",
    "hermes_cli/web_server_memory.py",
}


def bundled_patch():
    data = Path(__file__).with_name("secure-memory.patch").read_bytes()
    return data.replace(b"\r\n", b"\n")


def git(root, *args, data=b""):
    # Inherited worktree/index overrides must not redirect an explicit checkout.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    result = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True,
                            timeout=30, env=env)
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed. Check the checkout, staged changes and file permissions.")
    return result.stdout.strip()


def state(root, patch):
    if git(root, "rev-parse", "--show-prefix") or git(root, "rev-parse", "--is-inside-work-tree") != b"true":
        raise ValueError("Select the root of the Hermes Git checkout.")
    if git(root, "rev-parse", "--verify", "HEAD").decode() != REVISION:
        raise ValueError(f"Expected Hermes revision {REVISION}. Use a separate pinned checkout.")
    entries = re.findall(rb"^diff --git a/(\S+) b/\1\nindex ([0-9a-f]{40})\.\.([0-9a-f]{40}) 100644\n",
                         patch, re.MULTILINE)
    if (len(entries) != len(TARGETS) or {e[0].decode() for e in entries} != TARGETS
            or patch.count(b"diff --git ") != len(entries)):
        raise ValueError("Unexpected patch manifest.")
    git(root, "diff", "--cached", "--quiet", "HEAD", "--", *sorted(TARGETS))
    states = set()
    for name, old, new in entries:
        path = root / name.decode()
        if not path.is_file() or path.resolve() != path or path.is_symlink():
            raise ValueError("Missing or redirected Desktop file.")
        blob = git(root, "hash-object", "--stdin", data=path.read_bytes().replace(b"\r\n", b"\n"))
        if blob not in (old, new):
            raise ValueError(f"Local changes in {name.decode()}. No automatic overwrite.")
        states.add("installed" if blob == new else "unpatched")
    if len(states) != 1:
        raise ValueError("Partial installation. Inspect the four files before retrying.")
    return states.pop()


def manage(directory, action):
    root = Path(directory).resolve(strict=True)
    patch = bundled_patch()
    current = state(root, patch)
    flags = ["--reverse"] if current == "installed" else []
    git(root, "apply", "--check", *flags, "-", data=patch)
    if action == "check":
        return current
    desired = {"install": "installed", "remove": "unpatched"}[action]
    if current != desired:
        git(root, "apply", *flags, "-", data=patch)
        if state(root, patch) != desired:
            raise ValueError("Verification failed. Inspect the checkout before restarting.")
    return desired


def main():
    parser = argparse.ArgumentParser(description="Manage the secure memory patch in a trusted Hermes source checkout")
    parser.add_argument("action", choices=("check", "install", "remove"))
    parser.add_argument("checkout", type=Path, help="Hermes Git checkout root")
    args = parser.parse_args()
    try:
        result = manage(args.checkout, args.action)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"Desktop setup stopped. {exc}", file=sys.stderr)
        return 1
    print(f"Desktop source patch is {result}.")
    if args.action == "install":
        print("Restart the patched backend and rebuild Desktop. Permission details require LOCAL_MEMORY_DESKTOP_STATUS=1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
