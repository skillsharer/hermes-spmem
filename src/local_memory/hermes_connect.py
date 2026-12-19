"""One-command synthetic demo and disposable native provider connection."""
from __future__ import annotations

import argparse
from importlib.metadata import entry_points
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from .hermes_check import validate_config
from .hermes_runtime import config_for
from .ipc import prompt_password
from .platform_security import private_directory, create_private_file, private_file, privileged
from . import residue
from .service import Service
from .task_client import TaskClient
from .vault import Vault


def provider_class():
    matches = [ep for ep in entry_points(group="hermes_agent.memory_providers") if ep.name == "secure_memory"]
    if len(matches) != 1 or matches[0].value != "local_memory.hermes_provider:SecureMemoryProvider":
        raise RuntimeError("Missing or ambiguous provider installation")
    from agent.memory_provider import MemoryProvider
    cls = matches[0].load()
    if not issubclass(cls, MemoryProvider):
        raise RuntimeError("Incompatible Hermes interface")
    return cls


def write_private(path, text):
    create_private_file(path)
    private_file(path)
    path.write_text(text, encoding="utf-8")


def create_profile(root, model, port):
    profile = root / "hermes"
    private_directory(profile)
    config = config_for(model, port, [])
    validate_config(config)
    write_private(profile / "config.yaml", json.dumps(config, indent=2))
    return profile


def demo(root):
    """No model, IPC or outside accounts. Caller can only select synthetic data."""
    cls = provider_class()
    profile = create_profile(root, "synthetic", 8000)
    with Vault(root / "private" / "demo.db", secrets.token_urlsafe(32)) as vault:
        service = Service(vault, 1000)
        for scope, kind, value in [("demo", "fact", f"Orchid uses bounded retries {residue.ALLOWED}"),
                                   ("other", "fact", f"Orchid hidden scope {residue.HIDDEN}"),
                                   ("demo", "secret", f"Orchid hidden key {residue.SECRET}")]:
            service.execute(1000, dict(action="put", namespace=scope, kind=kind, content=value))
        grant = service.execute(1000, dict(action="grant", uid=1001, task="demo", scopes=["demo"],
                                           actions=["search"], ttl=60))

        def transport(request):
            return {"ok": True, "result": service.execute(1001, request)}

        class DemoProvider(cls):
            def _new_client(self):
                return TaskClient(transport, grant["token"], profile)

        provider = DemoProvider()
        try:
            provider.initialize("demo", hermes_home=str(profile), agent_context="primary")
            reply = json.loads(provider.handle_tool_call("secure_memory_search", {"query":"Orchid"},
                                                         hermes_home=str(profile)))
            if not reply["ok"] or [r["content"] for r in reply["result"]] != [f"Orchid uses bounded retries {residue.ALLOWED}"]:
                raise RuntimeError("Unexpected recall")
            service.execute(1000, dict(action="revoke_lease", target_token=grant["token"]))
            denied = json.loads(provider.handle_tool_call("secure_memory_search", {"query":"Orchid"},
                                                          hermes_home=str(profile)))
            if denied.get("ok") is not False:
                raise RuntimeError("Revocation check failed")
        finally:
            provider.shutdown()
    report = residue.scan([root], {**residue.MARKERS, "lease": grant["token"]})
    print(json.dumps({"residue": report}, sort_keys=True))
    if residue.exit_code(report):
        return residue.exit_code(report)
    print("PASS: secure_memory discovered. One allowed fact, no hidden records. Revocation enforced.")
    print("Synthetic in-process test only. No live IPC, Hermes agent session or model was used.")
    return 0


def task_environment(root, args):
    if privileged():
        raise PermissionError("Use a restricted task account")
    profile = create_profile(root, args.model, args.port)
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "TERM", "VIRTUAL_ENV"}}
    env.update(HOME=str(root), USERPROFILE=str(root), HERMES_HOME=str(profile),
               LOCAL_MEMORY_HERMES_HOME=str(profile), NO_PROXY="127.0.0.1",
               TEMP=str(root), TMP=str(root), TMPDIR=str(root), PYTHONDONTWRITEBYTECODE="1")
    if os.name == "nt":
        env.update(LOCAL_MEMORY_PIPE=args.pipe, LOCAL_MEMORY_OWNER_SID=args.owner_sid)
    else:
        env.update(LOCAL_MEMORY_SOCKET=str(args.socket), LOCAL_MEMORY_OWNER_UID=str(args.owner_uid))
    if args.token_file:
        path = args.token_file.absolute()
    else:
        path = root / "lease"
        write_private(path, prompt_password("Short-lived task lease (hidden): "))
    env["LOCAL_MEMORY_TOKEN_FILE"] = str(path)
    return env


def connect(root, args):
    env = task_environment(root, args)
    # Verify the actual OS peer and lease before importing the Hermes CLI.
    auditing = getattr(args, "audit_trial", False)
    client = TaskClient.from_env(env)
    try:
        if not {"search","read"} & client.check():
            raise PermissionError("This trial requires read or search")
        if auditing:
            from .task_client import _token_file
            rows = client.call("search", query=residue.QUERY, limit=5)
            if (len(rows) != 1 or residue.ALLOWED not in rows[0]["content"]
                    or any(v in rows[0]["content"] for v in (residue.HIDDEN, residue.SECRET))):
                raise PermissionError("Unexpected audit fixture")
            markers = {**residue.MARKERS, "lease": _token_file(env)}

    finally:
        client.close()
    # Fresh interpreter so all Hermes imports resolve the temporary profile.
    code = "from local_memory.hermes_check import check; check()"
    try:
        if subprocess.run([sys.executable, "-I", "-c", code], env=env, cwd=root).returncode:
            raise RuntimeError("Hermes preflight failed")
        print("Hermes provider and live lease verified.", flush=True)
        if args.check_only:
            return 0
        code = subprocess.run([sys.executable, "-I", "-m", "hermes_cli.main", "chat",
                               "--toolsets", "memory"], env=env, cwd=root).returncode
    finally:
        if auditing:
            report = residue.scan([root], markers, lease_file=None if args.token_file else Path(env["LOCAL_MEMORY_TOKEN_FILE"]))
            print(json.dumps({"residue": report}, sort_keys=True))
    return code or (residue.exit_code(report) if auditing else 0)


def main():
    parser = argparse.ArgumentParser(description="Try secure_memory without changing an existing Hermes profile")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Synthetic provider smoke test with no network or model")
    live = commands.add_parser("connect", help="Temporary provider-only profile for a live task lease")
    live.add_argument("--model", required=True)
    live.add_argument("--port", type=int, default=8000)
    live.add_argument("--token-file", type=Path)
    mode = live.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--audit-trial", action="store_true",
                      help="Require the synthetic OrchidAudit fixture and scan the temporary tree after chat")
    if os.name == "nt":
        live.add_argument("--pipe", required=True)
        live.add_argument("--owner-sid", required=True)
    else:
        live.add_argument("--socket", type=Path, required=True)
        live.add_argument("--owner-uid", type=int, required=True)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="secure-memory-") as directory:
            root = Path(directory).resolve()
            if args.command == "demo":
                return demo(root)
            return connect(root, args)
    except (ModuleNotFoundError, ImportError):
        print("Hermes import failed. Install both packages in the same Python environment.", file=sys.stderr)
    except (Exception, KeyboardInterrupt):
        print("Connection failed. Check the provider installation, local endpoint, task identity and lease.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
