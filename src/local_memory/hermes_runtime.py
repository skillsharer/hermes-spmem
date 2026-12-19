"""Fresh, memory-backed Hermes profile for the trusted Linux task launcher.

This is a containment check and bootstrap, not a sandbox or a new storage engine.
Never use this outside the existing isolated task boundary.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys

from .service import namespace
from .task_client import TaskClient

WORK = Path("/work")
ID = re.compile(r"[0-9a-f]{32}")
SKILL = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}")


def mount_table(text):
    """Parse Linux mountinfo including escaped mountpoint names."""
    result = {}
    for line in text.splitlines():
        left, right = line.split(" - ", 1)
        fields, fs = left.split(), right.split()
        path = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
        result.setdefault(path, []).append((fs[0], set(fields[5].split(","))))
    return result


def validate_mounts(table):
    def one(path):
        entries = table.get(path, [])
        if len(entries) != 1:
            raise PermissionError("Ambiguous or missing mount")
        return entries[0]
    if "ro" not in one("/")[1]:
        raise PermissionError("Read-only task root required")
    for path in ("/work", "/tmp", "/var/tmp"):
        fs, opts = one(path)
        if fs != "tmpfs" or not {"rw", "nosuid", "nodev", "noexec"} <= opts:
            raise PermissionError("Restricted tmpfs required")
        if any(p.startswith(path + "/") for p in table):
            raise PermissionError("Unexpected nested task mount")
    # Reject unexpected writable persistent mounts. Docker injects these
    # root-owned files; inspect their actual permissions in verify_boundary.
    for path, mounts in table.items():
        for fs, opts in mounts:
            if "rw" not in opts or fs in {"tmpfs", "devtmpfs", "proc", "sysfs", "devpts", "cgroup", "cgroup2", "mqueue"}:
                continue
            if path not in {"/etc/hosts", "/etc/hostname", "/etc/resolv.conf"}:
                raise PermissionError("Unexpected writable persistent mount")


def verify_boundary():
    if not sys.platform.startswith("linux") or os.getuid() == 0 or os.getuid() != os.geteuid():
        raise PermissionError("Restricted Linux task identity required")
    validate_mounts(mount_table(Path("/proc/self/mountinfo").read_text()))
    for name in ("/etc/hosts", "/etc/hostname", "/etc/resolv.conf"):
        if os.access(name, os.W_OK):
            raise PermissionError("Writable host metadata")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    if status["NoNewPrivs"].strip() != "1" or any(int(status[k], 16) for k in ("CapEff", "CapPrm", "CapAmb")):
        raise PermissionError("Task privileges not restricted")
    if set(os.listdir("/sys/class/net")) != {"lo"}:
        raise PermissionError("Private loopback network required")
    # cgroup v2: check the effective task cgroup, not merely a command flag.
    cgroup, = [line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")]
    if not cgroup.startswith("/") or ".." in Path(cgroup).parts:
        raise PermissionError("Unexpected task cgroup")
    limit = Path("/sys/fs/cgroup") / cgroup.lstrip("/") / "memory.swap.max"
    if limit.read_text().strip() != "0":
        raise PermissionError("Task swap must be disabled")
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def config_for(model, port, skills):
    if not MODEL.fullmatch(model) or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid local model selector")
    return {
        "model": {"default": model, "provider": "custom", "base_url": f"http://127.0.0.1:{port}/v1"},
        "fallback_providers": [], "toolsets": ["memory"],
        "memory": {"provider": "secure_memory", "memory_enabled": False, "user_profile_enabled": False,
                   "prefetch_spill_enabled": False, "nudge_interval": 0},
        "agent": {"disabled_toolsets": ["session_search", "terminal", "file", "skills", "web"]},
        "skills": {"external_dirs": [], "create_dir": "", "project_discovery": False,
                   "trusted_project_dirs": [], "auto_load": list(skills), "inline_shell": False},
        "telemetry": {"shared_metrics": {"enabled": False, "send": False}},
        "updates": {"check": False, "pre_update_backup": "off"},
        "security": {"allow_lazy_installs": False, "protected_instruction_files": True},
    }


def _write(path, content):
    with path.open("x", encoding="utf-8", newline="") as stream:
        os.chmod(path, 0o600)
        stream.write(content)


def prepare_profile(work, config):
    """Caller must first verify work is a private disposable mount."""
    home = work / "profile-home"
    home.mkdir(mode=0o700)  # exclusive; never reuse an existing profile
    profile = home / ".hermes"
    profile.mkdir(mode=0o700)
    for name in ("tmp", "cache", "config", "data", "state"):
        (home / name).mkdir(mode=0o700)
    (profile / "skills").mkdir(mode=0o700)
    _write(profile / "config.yaml", json.dumps(config, indent=2))
    return profile


def task_env(original, profile, write_namespace=None, capture=False):
    if capture and not write_namespace:
        raise ValueError("Capture requires a proposal namespace")
    home = profile.parent
    env = {k: original[k] for k in ("LOCAL_MEMORY_SOCKET", "LOCAL_MEMORY_OWNER_UID",
                                   "LOCAL_MEMORY_TOKEN_FILE", "CREDENTIALS_DIRECTORY") if k in original}
    env.update({"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
                "HOME": str(home), "HERMES_HOME": str(profile), "LOCAL_MEMORY_HERMES_HOME": str(profile),
                "TMPDIR": str(home/"tmp"), "TMP": str(home/"tmp"), "TEMP": str(home/"tmp"),
                "XDG_CACHE_HOME": str(home/"cache"), "XDG_CONFIG_HOME": str(home/"config"),
                "XDG_DATA_HOME": str(home/"data"), "XDG_STATE_HOME": str(home/"state"),
                "NO_PROXY": "127.0.0.1", "PYTHONDONTWRITEBYTECODE": "1",
                "LOCAL_MEMORY_CAPTURE_TURNS": "1" if capture else "0"})
    if write_namespace:
        env["LOCAL_MEMORY_WRITE_NAMESPACE"] = namespace(write_namespace)
    return env


def owner_record(client, record_id, kinds, *, instruction=False):
    if not ID.fullmatch(record_id):
        raise ValueError("Expected opaque record ID")
    record = client.call("read", id=record_id)
    if (record.get("id") != record_id or record.get("origin") != "owner" or record.get("status") != "active"
            or record.get("kind") not in kinds or (instruction and record.get("authority") != "instruction")):
        raise PermissionError("Explicit owner-authored active record required")
    content = record["content"]
    if not isinstance(content, str) or not content.strip() or len(content) > 64000:
        raise ValueError("Invalid record content")
    return content


def materialize(client, profile, *, prompt_id, soul_id=None, skills=None):
    """All content arrives via the same read authorization; no native path import."""
    skills = skills or {}
    if len(skills) > 8 or any(not SKILL.fullmatch(name) for name in skills):
        raise ValueError("Invalid skill selection")
    prompt = owner_record(client, prompt_id, {"fact", "document"})
    # Resolve all records before writing any; forbidden IDs abort startup.
    soul = owner_record(client, soul_id, {"document"}, instruction=True) if soul_id else None
    content = {name: owner_record(client, id_, {"skill"}, instruction=True) for name, id_ in skills.items()}
    if soul is not None:
        _write(profile / "SOUL.md", soul)
    for name, text in content.items():
        directory = profile / "skills" / name
        directory.mkdir(mode=0o700)
        _write(directory / "SKILL.md", text)
    return prompt


def parse_skills(values):
    result = {}
    for value in values:
        name, sep, id_ = value.partition("=")
        if not sep or not SKILL.fullmatch(name) or not ID.fullmatch(id_) or name in result:
            raise ValueError("Use unique skill-name=record-id bindings")
        result[name] = id_
    if len(result) > 8:
        raise ValueError("Too many skills")
    return result


def run(args):
    verify_boundary()
    os.umask(0o077)
    skills = parse_skills(args.skill)
    config = config_for(args.model, args.port, skills)
    profile = prepare_profile(WORK, config)
    env = task_env(os.environ, profile, args.write_namespace, args.capture_turn)
    os.environ.clear()
    os.environ.update(env)
    os.chdir(profile.parent)
    client = TaskClient.from_env()
    try:
        actions = client.check()
        if "read" not in actions:
            raise PermissionError("Read lease required")
        if getattr(args, "deliver_result", False) != ("deliver" in actions):
            raise PermissionError("Explicit result delivery must match the lease")
        prompt = materialize(client, profile, prompt_id=args.prompt_id, soul_id=args.soul_id, skills=skills)
    finally:
        client.close()
    # Do not put content in native argv, environment, Docker metadata or stdout.
    # The outer watchdog destroys this whole task filesystem, including on failure.
    from .hermes_check import check
    check()
    with open(os.devnull, "rb") as source, open(os.devnull, "wb") as sink:
        os.dup2(source.fileno(), 0)
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    from cli import main as hermes_main
    options = dict(query=prompt, oneshot=True, model=args.model, provider="custom",
                   base_url=config["model"]["base_url"], api_key="local-only",
                   toolsets="memory", skills=list(skills) or None, quiet=True)
    if getattr(args, "deliver_result", False):
        from .hermes_result import run_and_deliver
        output_client = TaskClient.from_env()
        try:
            run_and_deliver(hermes_main, output_client, **options)
        finally:
            output_client.close()
    else:
        hermes_main(**options)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Experimental isolated local Hermes one-shot task")
    parser.add_argument("--prompt-id", required=True, help="Owner-authored task record ID; never plaintext")
    parser.add_argument("--soul-id")
    parser.add_argument("--skill", action="append", default=[], metavar="NAME=ID")
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--write-namespace")
    parser.add_argument("--capture-turn", action="store_true")
    parser.add_argument("--deliver-result", action="store_true", help="Deliver final answer to owner-preallocated encrypted receipt")
    args = parser.parse_args()
    try:
        return run(args)
    except Exception:
        print("Protected Hermes task failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
