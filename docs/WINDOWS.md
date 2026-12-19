# Native Windows memory service (v0.4.2 experimental)

Windows 10/11 and recent Windows Server on local NTFS are intended targets.
Implementation uses pywin32 (installed only on Windows), no WSL, network,
Docker, or VM required for the native memory service. The full isolated task
launcher is **not** implemented yet. Do not run real sensitive data until the
Windows CI probes and deployment review pass. No Windows host was available
during implementation.

## Security model
- Dedicated non-admin service account and separate non-admin agent accounts.
  Service owner is the actual process TokenUser SID. Never run as an administrator
  or LocalSystem. CLI rejects administrator token group membership.
- Private vault directory created with a protected NTFS DACL for owner and
  SYSTEM, with inheritable access for SQLite sidecars. Existing directories and
  files are validated, not silently repaired. Reject broad ACLs, mismatched
  owners, reparse points, network/UNC paths and non-fixed/non-NTFS volumes.
  Use a trusted parent directory in the service profile; protect ancestors
  against modification/rename by agent accounts. Never use synchronized or
  shared storage. Administrator and SYSTEM remain trusted.
- Named pipe has a protected DACL, first-instance restriction, remote-client
  rejection and explicit allowlist of task SIDs. Agent permissions exclude
  FILE_CREATE_PIPE_INSTANCE. Client checks actual pipe owner SID before
  transmitting payload. Server reads a bounded frame, uses named-pipe
  client impersonation to retrieve TokenUser SID and reverts before accessing
  the vault. On reversion failure process exits. No JSON identity is trusted.
- Owner issues short-lived scope/action lease to SID, not username. Legacy
  encrypted record fields `uid` and `origin_uid` may hold a Windows SID string.
  Vault version/format and cryptography are otherwise unchanged. A bearer token
  is not a vault key. One active lease per principal.
- Exclusive Windows file open locks maintenance; backup/restore publish only
  verified files without overwrite using NTFS hard links. File contents flushed;
  unlike POSIX fsync(directory), directory entry power-loss durability is not
  guaranteed. Keep multiple verified backups. Locked file ACL checks and
  interrupted maintenance require real Windows validation.
- Windows I/O uses bounded length-prefixed messages and overlapped timeouts.
  Serial service still susceptible to denial of service; not a sandbox. No
  remote credential use broker, SCM registration, network policy or task process
  creation. A compromised running administrator can bypass these boundaries.
  An authorized agent can retain content it receives.

## Synthetic manual setup

Use disposable Windows VM or test machine. Administrator provisions a standard
local account for the vault owner and a different standard user for each task.
Do not give task accounts administrator, service-management or debug privileges.
Install application and Python dependencies from trusted source and ensure the
agent cannot modify the owner's executable, packages, configuration or inputs.
The service process runs under the dedicated owner account; no automatic
Windows Service Control Manager install is performed.

From each account find its canonical SID using:

```powershell
local-memory identity
```

As the dedicated owner, with an existing trusted parent (not a shared folder),
create private storage and start the foreground service:

```powershell
local-memory prepare --directory "$env:LOCALAPPDATA\LocalMemoryVault"
local-memory serve --db "$env:LOCALAPPDATA\LocalMemoryVault\vault.db" --pipe demo --allow-sid AGENT_SID
```

Replace AGENT_SID with the real restricted account SID. The pipe name is a
short local name, not a path; no remote transport. Use strong passphrase at
the prompt. Open another owner terminal, then:

```powershell
$ownerSid = (local-memory identity | ConvertFrom-Json).principal
'{"action":"put","namespace":"demo","kind":"fact","content":"synthetic fact"}' |
  local-memory call --pipe demo --owner-sid $ownerSid
'{"action":"grant","principal":"AGENT_SID","task":"demo","scopes":["demo"],"actions":["read","search"],"ttl":300}' |
  local-memory call --pipe demo --owner-sid $ownerSid
```

Pass token to task via protected channel, never shell history, arguments,
persistent environment or model context. The agent-side integration must read
the token and expected owner SID from trusted configuration/input, and use
`local_memory.windows_pipe.request("demo", payload, owner_sid=expected_sid)`.
A configuration that an untrusted agent can replace is not server authentication.
Never run an agent under the owner account. Do not expose owner console or
trusted configuration to the agent.

Stop the service before offline maintenance (verify/backup/restore/rotate/import).
Same CLI commands and authenticated vault format as Linux/macOS, using absolute
Windows paths. For moving a backup between platforms, copy it into a newly
prepared owner-only directory using trusted means; verify ACL/owner before restore.
No implicit ACL repair of externally copied files is performed.

## Validation
Windows CI installs pywin32, runs common policy/maintenance tests, native
pipe tests (including wrong-server-owner rejection), and a privileged disposable
CI probe with two standard-user logon tokens. This creates temporary accounts,
uses thread impersonation for actual NTFS and named pipe access checks, then
deletes accounts. It is not a separate untrusted process sandbox test.
No Windows CI result verified in the Linux development environment; do not
infer success from tests passing with simulated SID policy locally.

References: [Named pipe ACLs](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights),
[client impersonation](https://learn.microsoft.com/en-us/windows/win32/ipc/impersonating-a-named-pipe-client),
[file security](https://learn.microsoft.com/en-us/windows/win32/fileio/file-security-and-access-rights).
