# Security policy

This is an experimental data-minimizing engine, not a hardened secrets store.

## Trust boundaries

- Core runtime uses SQLite and the Python standard library. There is no network
  client, telemetry route, endpoint configuration, or automatic download.
- Optional GGUF inference loads a user-supplied local file in-process. The
  native library, model files, operating system, and any custom model
  implementation must be trusted. This project does not provide an OS sandbox.
- Raw turns and drafts are transient within the API; the caller can still
  record them, and process memory, swap, or crash dumps may retain them.
- Explicit approval and screening gate writes. Detection covers common patterns
  only; unknown secrets, indirect identifiers, confidential facts and prompt
  injections may pass. No automatic extraction is committed.
- SQLite stores approved text, a normalized deduplication key and optional
  vectors in plaintext. POSIX file mode checks reduce accidental local exposure,
  but are not encryption. A trusted private parent directory is required.
- Separate database files separate profiles logically, not cryptographically.
- `secure_delete` and row deletion are best effort; they cannot guarantee
  physical erasure from filesystems, disk media or backups.
- Retrieval returns untrusted data. Calling apps must prevent unwanted
  disclosure when using remote models or tools.

## Before production

Test with synthetic canaries, perform adversarial leakage and utility evaluation,
run real GGUF integration under OS-enforced egress denial, and audit the host
application's logging and storage. Use encrypted volumes and restricted OS
identities if handling sensitive material. Establish actual user consent at the
application layer. Do not rely on the approval boolean as an authentication
mechanism.

Report suspected issues privately without sharing real sensitive contents.
