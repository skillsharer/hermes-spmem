# Threat model and limitations — v0.3.0

Research prototype only. Do not use production credentials or real sensitive
data until deployment, recovery and external review milestones are complete.

## Implemented boundary
- AES-GCM per record (96-bit random nonce, AAD binds opaque object ID), wrapped
  random DEK, scrypt N=2^17/r=8/p=1, random salt. Wrong passphrases fail closed.
  Use a high-entropy passphrase; offline guessing remains possible.
- Content, namespace, origin, authority, status and audit payload encrypted;
  SQLite schema, IDs, count, lengths, file and operation patterns remain visible.
  No plaintext FTS, vector index, or temporary database. SQLite is **not**
  SQLCipher; a generic client can open it and inspect ciphertext/metadata.
  Authentication detects modified ciphertext, not deletion, rollback or replay
  of previously valid ciphertext. No claim of whole-file integrity.
- Linux AF_UNIX/SO_PEERCRED authenticates the connecting UID. The trusted owner
  UID has full access; the task must run under a different, restricted UID.
  Bearer tokens are in service memory only, bound to UID and exact namespace/
  action, expire using monotonic time and disappear on restart. A process with
  the same agent UID and token can use it. Separate UIDs/workspaces per concurrent
  mutually untrusted tasks are a deployment requirement. Root/admin, sudo,
  ptrace and writable service code/config are outside the protection boundary.
- Agent cannot read secret or evidence records even with a valid scope. No
  credential-use broker exists yet; do not make a generic raw secret read tool.
- Agent proposals cannot activate or gain owner authority by supplied JSON
  metadata. Every proposal requires review. This does not classify natural
  language, track full model input lineage, propagate all source confidentiality,
  or prevent poisoning of owner-approved data. Evidence-only labels do not
  control model behavior. Review is a security-sensitive act.
- Search authorizes before scoring. The service decrypts records inside its
  trusted process; scanning unrelated records can leak aggregate timing.
  Responses, queries, audit, storage and request limits need further review for
  side channels, resource abuse and denial of service.

## Explicit non-goals / remaining work
A compromised running host/root can access RAM, change code or intercept owner
input. A compromised authorized agent can retain, transmit or transform
already disclosed data. There is no OS sandbox, egress denial, remote-model
protection, local model integration, credential broker, secure erasure, key
rotation, tested backup/restore or OS keychain. Memory and swap/crash dumps can
contain plaintext; terminal/client output and native Hermes logs remain outside
the service. Operating system ACLs/encrypted disk and locked-down identities
are required, not automatically installed. No MAC or Windows support yet.
Service is serial and local clients can cause denial of service; requests are
bounded and have per-read timeout, not a global rate or resource quota.
Audit records are encrypted but not append-only against the owner or host.
Successful operations and audit are committed before release; malformed requests,
internal failures and OS-level bypass attempts are not comprehensively audited.
No external penetration test, OS multi-user deployment test or formal proof.
Report suspected security issues privately using synthetic examples.

References: [cryptography AEAD](https://cryptography.io/en/latest/hazmat/primitives/aead/),
[scrypt](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/),
[Linux unix(7)](https://man7.org/linux/man-pages/man7/unix.7.html).
