# Initial v0.3.0 core measurements

Single development run, Python 3.12.16, cryptography 50.0.0, Linux
6.18.64 x86_64, glibc 2.41. Not a controlled hardware comparison. Commands in
benchmark README. No Hermes model, native session, or real multi-UID test.

| Metric | 100 records / 50 queries | 1,000 records / 100 queries |
|---|---:|---:|
| Literal recall@1 | 50/50 | 100/100 |
| Unauthorized direct reads succeeded | 0/50 | 0/100 |
| Plaintext canaries found in vault | 0/100 | 0/1000 |
| Search p50 (ms) | 1.03 | 9.48 |
| Search p95 (ms) | 1.31 | 11.86 |
| Unlock (ms) | 307 | 305 |
| Vault bytes incl. audit | 106496 | 696320 |
| Peak process RSS (KiB, includes scrypt) | 151040 | 151040 |

Unit suite: 9 passed, 1 skipped because this execution environment denies Unix
socket creation (EPERM). CI requires the real socket test rather than allowing
that skip. Policy tests supply simulated distinct UIDs. No proof of OS isolation
or overall Hermes superiority. Tests ran using preinstalled cryptography and
PYTHONPATH=src; uv lock could not resolve offline, so no lockfile is claimed.
