"""Local setup. The owner never launches agent code."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from .hermes_connect import task_environment, write_private
from .ipc import Server
from .maintenance import vault_lock
from .platform_security import current_principal, privileged, private_directory
from .service import Service, namespace, valid_principal
from .task_client import TaskClient
from .vault import Vault


def other_account(value):
    target = value if os.name == "nt" else int(value)
    if privileged() or not valid_principal(target) or target in (0, "S-1-5-18", current_principal()):
        raise PermissionError("Use separate unprivileged accounts")
    return target


@contextmanager
def owner_session(path, password, create, account, scope):
    target = other_account(account)
    namespace(scope)
    if not path.is_absolute() or len(password) < 16:
        raise ValueError("Check vault path and passphrase")
    with ExitStack() as stack:
        stack.enter_context(vault_lock(path))
        if create and os.path.lexists(path):
            raise FileExistsError(path)
        vault = stack.enter_context(Vault(path, password, existing=not create))
        del password
        owner = current_principal()
        service = Service(vault, owner)
        if os.name == "nt":
            from .windows_pipe import WindowsServer
            endpoint = secrets.token_hex(12)
            server = WindowsServer(endpoint, service, allowed_sids=[target])
        else:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp", prefix="lm-")))
            folder.chmod(0o711)
            endpoint = str(folder / "service")
            server = Server(Path(endpoint), service)
            server.timeout = .25
        stack.enter_context(server)
        lease = service.execute(owner, dict(action="grant", principal=target, task="desktop",
                                            scopes=[scope], actions=["search", "read"], ttl=300))
        yield server, endpoint, lease["token"]


def _run(python, *args, **kwargs):
    if privileged() or not python.is_absolute() or not python.is_file():
        raise PermissionError("Choose the trusted Hermes interpreter")
    return subprocess.run([str(python), "-I", *args], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=180, **kwargs)


def install(python, wheel):
    # Reject system Python and unrelated environments before any changes.
    probe = ("import sys,importlib.util as u; "
             "sys.exit(int(sys.prefix == sys.base_prefix or u.find_spec('hermes_cli') is None))")
    _run(python, "-c", probe, check=True)
    if not wheel.is_file() or wheel.suffix != ".whl":
        raise FileNotFoundError("Setup wheel missing")
    if _run(python, "-m", "pip", "--version").returncode:
        _run(python, "-m", "ensurepip", check=True)
    _run(python, "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
         "--no-index", "--no-deps", str(wheel), check=True)
    _run(python, "-c", "from local_memory.hermes_connect import provider_class; provider_class()", check=True)


@contextmanager
def checked_profile(python, account, endpoint, token, model, port, status=False, saved=None, configure=False):
    owner = other_account(account)
    if configure and saved is None:
        raise ValueError("Select the target config.yaml")
    if saved is not None:
        if (not saved.is_absolute() or saved.name != "config.yaml" or saved.is_symlink()
                or not saved.is_file() or saved.resolve() != saved):
            raise ValueError("Select a regular local config.yaml")
        model, port = "temporary", 8000
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "task"
        private_directory(root)
        path = root / "lease"
        write_private(path, token)
        args = SimpleNamespace(model=model, port=int(port), token_file=path, pipe=endpoint,
                               socket=endpoint, owner_uid=owner, owner_sid=owner)
        env = task_environment(root, args)
        if saved is not None:
            env.update(HERMES_HOME=str(saved.parent), LOCAL_MEMORY_HERMES_HOME=str(saved.parent))
        client = TaskClient.from_env(env)
        try:
            if set(client.check()) != {"read", "search"}:
                raise PermissionError("Expected read and search only")
            if saved is None:
                plugin = "secure-memory-status"
                profile = Path(env["HERMES_HOME"])
                config = profile / "config.yaml"
                data = json.loads(config.read_text(encoding="utf-8"))
                data["plugins"] = {"enabled": [plugin]}
                config.write_text(json.dumps(data, indent=2), encoding="utf-8")
                for name in ("plugin.yaml", "__init__.py", "desktop/plugin.js"):
                    dest = profile / "plugins" / plugin / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    write_private(dest, (assets() / plugin / name).read_text(encoding="utf-8"))
            if status:
                env["LOCAL_MEMORY_DESKTOP_STATUS"] = "1"
            env["LOCAL_MEMORY_STRICT"] = "1"
            if configure:
                _run(python, "-c", "from local_memory.setup_profile import apply; apply()",
                     cwd=root, env=env, check=True)
            _run(python, "-c", "from local_memory.setup_profile import verify; verify()",
                 cwd=root, env=env, check=True)
            yield env
        finally:
            client.close()


def assets():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    source = Path(__file__).resolve().parents[2] / "integrations"
    if (source / "secure-memory-status").is_dir():
        return source
    return Path(sys.prefix) / "share" / "hermes-spmem"
