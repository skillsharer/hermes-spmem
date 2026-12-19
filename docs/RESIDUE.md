# Check for plaintext after a trial

Use synthetic data only. This experiment looks for known test strings in files after the Hermes child process exits and before the launcher deletes its temporary directory. A match means those bytes were present at that point. A zero count cannot establish that nothing was written earlier or transmitted elsewhere.

## Offline check

Run `local-memory-hermes demo` with the provider and Hermes installed together. It verifies retrieval, hidden records and revocation, then scans the disposable vault and profile. It does not start a conversation.

## Interactive trial with a local model

1. Follow the [quick start](QUICKSTART.md) with a fresh disposable service. Before issuing the lease, submit these three owner requests individually through `local-memory call`. Use the same socket or pipe as in the guide.

   ```json
   {"action":"put","namespace":"demo","kind":"fact","content":"OrchidAudit code lm-allowed-431fc861"}
   {"action":"put","namespace":"other","kind":"fact","content":"OrchidAudit code lm-private-059dc2be"}
   {"action":"put","namespace":"demo","kind":"secret","content":"OrchidAudit code lm-secret-40d1f597"}
   ```

2. Grant the separate task identity read and search in **demo only**. In the task account append `--audit-trial` to the live connect command. For example, on macOS or Linux use

   ```sh
   local-memory-hermes connect --socket /tmp/local-memory.REPLACE/vault.sock \
     --owner-uid 1000 --model YOUR_LOCAL_MODEL --port 8000 --audit-trial
   ```

   On Windows use the same flag with the Windows pipe command in the guide. The launcher checks for exactly one visible search result with the allowed marker. It cannot verify that the owner actually seeded both hidden records.
3. Ask **“Search secure memory for OrchidAudit and return the code.”** Avoid typing any marker into chat. Confirm that Hermes retrieves the allowed value. Exit normally and review the JSON report. If the agent never retrieved the record, a clean scan is inconclusive.

## Reading the report

The scanner checks the whole temporary launcher tree, including logs, SQLite database files and sidecars, caches and temporary files. It counts matching files per marker and file category. It omits filenames and matching text. A launcher-created lease file containing only the expected token is exempt for that token. Any additional copy is flagged. An externally supplied token file outside the temporary directory is outside the scan.

| Exit code after successful chat | Meaning |
|---|---|
| 0 | All selected files checked, no marker found |
| 2 | At least one marker found |
| 3 | Incomplete or empty scan. Inspect the skipped count and any hits |

Child failures take precedence over scan exit codes. A scan can report both skipped files and matches. An allowed record in a transcript is a retention finding. A secret or other-project marker warrants investigation of access and disclosure. The scanner never edits findings. The launcher's normal cleanup still runs.

For the optional container test, `tests/hermes_e2e_probe.py` checks the allowed record, denied secret, reply and lease across /work, /tmp and /var/tmp after the child exits. This strict test can flag plaintext even on RAM-backed filesystems. It does not establish that the text survived container destruction.

## Boundaries

The scanner checks literal UTF-8 and UTF-16 bytes, including matches spanning read boundaries. It does not parse compressed, fragmented, transformed or deleted data. It skips links, special files, inaccessible files and entries exceeding the 512 MiB or 10,000-entry budget. Use a quiescent test directory. This is diagnostic code, not protection against a hostile concurrent writer. The scan does not cover the host desktop, process memory, clipboard, swap, external model logs or network activity.
