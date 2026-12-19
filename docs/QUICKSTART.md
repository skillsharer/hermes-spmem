# Try secure memory in Hermes

Use synthetic data throughout. The provider installs through the Hermes memory provider entry point. You can try it without editing your usual profile, copying SOUL.md or migrating any files.

## 1. Check discovery offline

From this repository, activate the virtual environment that contains Hermes and run

```sh
python -m pip install .
local-memory-hermes demo
```

With uv, use `uv pip install --python /absolute/path/to/hermes-venv/bin/python .` for the install step. Run the command from that environment. Both packages must be installed there because live checks use Python isolated mode, which ignores PYTHONPATH and user site packages.

Expect `PASS: secure_memory discovered. One allowed fact, no hidden records. Revocation enforced.`

This checks installed plugin metadata, the Hermes base class and an encrypted disposable vault with simulated identities. It needs no model, network, OS service or second account. For actual Hermes discovery and OS identity checks, continue below.

## 2. Start a disposable vault on Linux or macOS

Use two separate non-admin accounts. Install this package in the owner's own trusted environment too. Keep owner code and data outside the task account's write access. In the **task** account run `id -u` and give that number to the owner.

In an **owner** terminal run

```sh
LM_RUN=$(mktemp -d /tmp/local-memory.XXXXXXXX) || exit 1
chmod 711 "$LM_RUN"
mkdir -m 700 "$LM_RUN/private"
printf 'Directory %s, owner UID %s\n' "$LM_RUN" "$(id -u)"
local-memory serve --db "$LM_RUN/private/demo.db" --socket "$LM_RUN/vault.sock"
```

Enter a disposable vault passphrase at the prompt. Leave the service running. In another **owner** terminal substitute the printed directory and replace 1001 with the task UID.

```sh
LM_RUN=/tmp/local-memory.REPLACE
printf '%s\n' '{"action":"put","namespace":"demo","kind":"fact","content":"Orchid uses bounded retries"}' |
  local-memory call --socket "$LM_RUN/vault.sock" --owner-uid "$(id -u)"
printf '%s\n' '{"action":"grant","principal":1001,"task":"orchid","scopes":["demo"],"actions":["read","search"],"ttl":300}' |
  local-memory call --socket "$LM_RUN/vault.sock" --owner-uid "$(id -u)"
```

The grant prints a sensitive five-minute lease. Transfer only the value of `result.token` privately to the task account. Keep it out of chat, command arguments, logs and shell history. Never give Hermes the vault passphrase.

## 3. Check the connection and start chat

In the **task** account substitute the socket, owner UID, model name and port. Use a trusted local OpenAI-compatible server at `http://127.0.0.1:8000/v1` that accepts requests without an API key.

```sh
local-memory-hermes connect --socket /tmp/local-memory.REPLACE/vault.sock \
  --owner-uid 1000 --model YOUR_LOCAL_MODEL --port 8000 --check-only
```

On Windows follow [Windows setup](WINDOWS.md) for the service, SID allowlist and lease. In the task account use the matching pipe name and owner SID instead.

```powershell
local-memory-hermes connect --pipe demo --owner-sid OWNER_SID --model YOUR_LOCAL_MODEL --port 8000 --check-only
```

Enter the lease at the hidden prompt. Expect `Hermes provider and live lease verified.` This checks the service peer, read or search permission, temporary config and native Hermes loader without starting chat. If it fails, check the two accounts, environment and lease expiry. Only one live lease per task identity is allowed.

Repeat the command without `--check-only` and enter the same unexpired token. Ask **“Use secure_memory_search to find Orchid. What retry policy does it use?”** Expect bounded retries. Exit chat and stop the service with Ctrl+C to invalidate its leases. Remove only the disposable directory you created after stopping the server. Your existing Hermes data remains unchanged and unencrypted by this trial.

See [the plaintext trial](RESIDUE.md) to check what remains in the temporary workspace when chat exits.

## Privacy limits

The launcher selects secure_memory, disables native memory, user profile and recall spill, and requests the memory toolset. A temporary profile can contain plaintext and the lease file. Cleanup runs on normal exit and can fail after a crash. This is a convenience launcher with no OS sandbox or enforced network block. Check the model server's own logging and forwarding settings. A model can repeat anything it receives. Use [protected runtime](PROTECTED_RUNTIME.md) for isolation experiments and [provider details](HERMES.md) for manual configuration.
