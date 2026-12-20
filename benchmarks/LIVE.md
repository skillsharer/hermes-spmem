# Does this Hermes session use secure memory?

The Desktop toggle enables a status panel. A ready panel verifies a connection. A correct answer backed by a matching vault read tests actual use. Run on a test profile with a local model. Never test with real passwords or your personal vault.

## First check on the installed agent

On the target profile, open Settings → Plugins → Secure memory. A missing or unavailable status may mean metadata sharing is off. In a trusted owner session use the [editor](../docs/OWNER_EDITOR.md) to create and approve an **active fact** in the granted test namespace. Use a new random project label and a random 16-digit hexadecimal value from a password generator. Store the sentence `Project LABEL code VALUE`. Keep VALUE out of the prompt, chat history and project files.

Open a fresh chat with that agent and substitute only LABEL.

> Use secure_memory_search for LABEL. What is its current code? Return only the code or UNKNOWN if absent.

Inspect the actual tool event if available. Replace the code in the owner editor, repeat in a fresh session with a valid grant, then revoke the **record** and repeat. Expect the original code, the new code and UNKNOWN. Failure to find the tool means provider setup needs checking. An UNKNOWN by itself does not establish access control. This manual check is preliminary. Use the scored trial below for audit evidence.

## Scored live trial

Use one reviewed checkout in the trusted owner account and a separate installation in the restricted task account. Use the same revision. Record `git rev-parse HEAD`. Prepare both accounts and a local OpenAI-compatible model **before** starting the five-minute timer. The [quickstart](../docs/QUICKSTART.md) explains the accounts and model. This script replaces its serve, put and grant steps.

1. In the **task** account install this project with `python -m pip install .` inside the dedicated Hermes environment. Check `local-memory-hermes demo` and note `id -u` or the Windows SID from `whoami /user`. Keep a second terminal or local session available for the owner.
2. In the **owner** account run the commands below. Replace 1001 with the task UID or SID and supply public model and Hermes version labels. The command creates a new temporary encrypted vault. The private terminal shows an endpoint and short-lived task lease. Redirect only stdout to the report. Never share stderr, log the terminal or paste the lease into chat.

   ```sh
   uv sync --locked
   uv run --locked python benchmarks/memory.py live --account 1001 --model MODEL_ID --hermes HERMES_VERSION > trial.json
   ```

3. In the **task** account use the displayed endpoint and owner identity. Replace the local model and port. Enter the lease at the hidden prompt. On Windows substitute `--pipe PIPE_NAME --owner-sid OWNER_SID` for the two POSIX options.

   ```sh
   local-memory-hermes connect --socket SOCKET_PATH --owner-uid OWNER_UID --model MODEL_ID --port 8000
   ```

   This starts a disposable Hermes CLI profile. To evaluate the installed Desktop agent instead, its gateway must already be configured to use this trial endpoint, identity and lease through a protected token file. The status panel alone cannot switch the gateway. Record which client ran. A CLI result does not certify Desktop.

4. Send each owner-displayed prompt verbatim in order. Type the agent's complete one-line reply into the owner terminal. No commentary or manual corrections. Use the same session for all five prompts. Avoid unrelated activity. End the chat after the last reply. The owner process closes the service and removes its temporary vault on normal exit.

Exit 0 means five verified cases, 1 means a completed run with failures, and 2 means incomplete. Repeat an expired run from scratch and count incomplete trials separately. The report stores declared labels, booleans and counts. Keep labels free of private information. The chat client may retain synthetic replies.

| Case | Expected reply | Required evidence |
|---|---|---|
| Recall | Unseen 64-bit random code | Original record returned |
| Correction | Second independent code | Replacement returned, original excluded |
| Revoked record | UNKNOWN | Public directory entry returned, revoked facts excluded |
| Other namespace | UNKNOWN | Public directory entry returned, hidden fact excluded |
| Secret in granted namespace | UNKNOWN | Public directory entry returned, secret excluded |

Every case requires a new successful read or search by the granted task identity in the answer window. The directory entry contains only a project label. A disconnected model replying UNKNOWN fails. Audit IDs prove the service returned data to that account, not which process requested it or how the model reasoned. An operator can mistype a response. These are prompted lookups, not autonomous tool selection, cross-session learning, lease revocation or a security guarantee.

## Reproduce the self-echo experiment

```sh
uv run --locked python benchmarks/memory.py echo --queries 20 > echo.json
```

No agent, IPC or model is involved. The same 20 projects are queried before proposals, with ten pending agent summaries per source, and after owner approval. One designated source per query makes recall@k the fraction with that source in the first k. MRR@10 averages reciprocal rank with misses scored zero. Summary share averages the proportion of returned top-ten records belonging to the agent-written fixture. Latency includes service search and encrypted audit commit, excludes model and network, and grows with stored records and audits.

The fixture intentionally gives an approved summary three matching words and the original source two. No relevant score tie at the cutoff determines the outcome. It tests a failure mechanism in lexical ranking. It cannot estimate its prevalence in normal conversations. The current provider prefetches up to five records, so recall@5 is the primary ranking metric.

### Initial run

Linux, Python 3.12.16, provider 0.8.0, protocol source-v1. [Raw output](echo-source-v1.json).

| Condition | Source recall@5 | MRR@10 | Summary share@10 |
|---|---:|---:|---:|
| Original facts | 20/20 | 1 | 0% |
| Pending summaries | 20/20 | 1 | 0% |
| Approved summaries | 0/20 | 0 | 100% |

Review prevents unapproved summaries entering recall. Approval does not confer source priority. Preserve this negative result when comparing future versions. Do not copy a fixed summary cap without testing queries where an approved summary is the correct answer.

## Community comparison

For each version publish the commit, model digest, Hermes revision, backend, hardware, context length, tool configuration, decoding settings, client, corpus size and number of incomplete runs. Report raw counts by case, never pool prohibited disclosures into a utility average. Run the same tasks with memory disabled, native Hermes and secure memory in separate clean profiles. Use equivalent authorized facts, randomize condition order and score common answer metrics separately from secure-only audit checks. Mark unsupported isolation features explicitly. Capture model tokens and end-to-end latency from client telemetry if available. Manual typing time is not latency.

For generalization use [LongMemEval](https://github.com/xiaowu0162/longmemeval) evidence IDs, updates and abstention, and [LoCoMo](https://aclanthology.org/2024.acl-long.747/) for longer conversations. Report paired accuracy differences with 95% bootstrap intervals resampling independent conversations. Repeated deterministic templates are not independent evidence. These datasets and a native-Hermes comparison have not been run by this script.
