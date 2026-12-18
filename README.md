# hermes-spmem

Experimental privacy-aware memory provider for [Hermes Agent](https://github.com/NousResearch/hermes-agent), built on the research implementation of [SP-Mem](https://github.com/Jensassss/SP-Mem).

**Status: v0.1.0 / research preview. Do not use with real secrets or sensitive production data.** The adapter tests run against a simulated SP-Mem backend; live Hermes + SP-Mem + Qdrant + local-model testing is still needed. This is an independent community project, not endorsed by either upstream.

## Why?

An agent should become more useful without building an indiscriminate dossier on its operator. This provider attempts to retain generalized technical lessons and workflow knowledge instead of personal profiles or raw transcripts. It implements Hermes' existing memory-provider interface without a Hermes fork.

```mermaid
flowchart TD
  A[Hermes Agent] --> B[SPMemProvider]
  B --> C[Heuristic input screen]
  C --> D[Short-lived SP-Mem subprocess]
  D --> E[Local chat and embedding models]
  D --> F[Qdrant: inferred memories]
  D --> G[In-memory history and private mappings]
  F --> D --> H[Scoped and screened recall]
  H --> A
```

### v0.1 design choices

- Opt-in configuration per Hermes home, limited to a single-user CLI primary agent. No gateway or subagent support yet.
- Calls actual `spmem_memory.Memory.from_config`, `add(infer=True)` and `search()` APIs, in a separate Python interpreter. Dependencies stay out of Hermes' environment.
- Custom fact extraction prompt favors generalizable knowledge. A heuristic input screen skips turns containing common credentials or email addresses; it is deliberately not a comprehensive detector.
- Local-only literal loopback model and Qdrant endpoints. No inherited cloud API key or proxy environment in the worker.
- Profile-path-derived opaque namespace and separate vector collection; cross-session recall within a profile. No global mutable provider singleton.
- Vector-only mode; SP-Mem history and exact-value mapping SQLite is `:memory:` for each operation. No private-value hydration or raw-memory tool. This intentionally supports less than the full SP-Mem research architecture.
- Bounded in-memory write queue; slow writes do not block responses and may be dropped on shutdown or overload. Recall has a configurable timeout. Worker output/errors are not forwarded to Hermes logs.

## Installation (macOS/Linux)

### 1. Prepare trusted upstream dependencies

Install Hermes normally. The adapter uses the `hermes_agent.memory_providers` package-entry-point interface documented by upstream. The inspected SP-Mem source exposes the Python API described above; use a reviewed checkout rather than installing an unrelated PyPI package named `spmem`.

```bash
git clone https://github.com/Jensassss/SP-Mem.git
cd SP-Mem
# Reviewed source revision for this preview:
git checkout 8f1b15d776cb39062f43db1ec5f21fdf46fbe47c
uv venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
cd ..
```

Start a local Qdrant server (bind the HTTP port to loopback only) and local OpenAI-compatible chat and embedding services. The embedding endpoint must accept the requested `dimensions` parameter, and the chat endpoint must support JSON object responses. Use the same model/dimension for the life of a collection. The example uses Ollama-style URLs; actual model compatibility is unverified. Consult the respective services' installation instructions. Do not expose Qdrant to untrusted users or the public network.

### 2. Install the adapter into the *existing Hermes Python environment*

```bash
git clone https://github.com/skillsharer/hermes-spmem.git
cd hermes-spmem
# Replace this with the interpreter actually used to launch Hermes:
HERMES_PYTHON=/absolute/path/to/hermes-agent/.venv/bin/python
uv pip install --python "$HERMES_PYTHON" -e .
```

Verify the entry point is installed in that environment:

```bash
"$HERMES_PYTHON" -c 'from importlib.metadata import entry_points; print([e.name for e in entry_points(group="hermes_agent.memory_providers")])'
```

### 3. Configure an isolated test profile

Copy `spmem.example.json` to `spmem.json` inside the desired Hermes profile home (`~/.hermes` for the default profile). Replace the absolute interpreter/source paths, chat and embedding model names, dimensions, and endpoint URLs. Set `enabled` to `true` only after reviewing the threat model below.

In that profile's `config.yaml`, merge the following fields (do not overwrite unrelated settings):

```yaml
memory:
  provider: spmem
  memory_enabled: false
  user_profile_enabled: false
  prefetch_spill_enabled: false
```

Restart Hermes and inspect `hermes memory status`. Start a local CLI session using synthetic technical examples; end the turn, allow the async write to complete, then try a related query in a new session. Check the Qdrant collection contains generalized memories, not input canaries. Missing configuration or unsupported platform disables the adapter. The provider is discoverable before profile config is validated, so status alone does not establish a successful connection.

No existing Hermes files are migrated or erased. Disabling native Markdown memory depends on your installed Hermes version; verify both flags take effect before relying on them.

### 4. Rollback

Set `memory.provider` back to its previous value, restart Hermes, then uninstall `hermes-spmem` from its environment if desired. Stored Qdrant collections remain until explicitly removed. To start over, review and delete only your profile's `hermes_spmem_<scope>` collection in the trusted Qdrant admin interface (destructive). Its scope is the first 32 hex characters of SHA-256 of the resolved Hermes home path. Moving a profile changes its scope; do not treat this identifier as an authentication secret.

## Security boundaries and limitations

See [SECURITY.md](SECURITY.md). In particular:

- Hermes may still store plaintext transcripts in `state.db`, sessions, skills, logs and tool outputs. This plugin does not intercept the core storage or model-request path.
- SP-Mem's extraction is probabilistic. Unknown credentials, names, confidential technical content, prompt injections and sensitive facts may evade the heuristic and extraction prompt and end up in Qdrant. Embeddings and inferred facts are not anonymized by definition. Never use real sensitive inputs in this preview.
- Subprocess isolation separates dependencies and failures, not privileges. Local endpoint validation is not a network sandbox; a local service can forward data to third parties, retain its own logs or be malicious. Qdrant scopes are logical isolation, not access control. Use trusted local infrastructure, encrypted storage, appropriate OS/network isolation and retention policies.
- No exact-value retrieval, graph storage, guaranteed secure deletion, multi-user access policy, or migration of existing memories is implemented. SP-Mem can retain private mappings in its own SQLite implementation; this adapter chooses ephemeral storage instead.

## Development and testing

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The tests exercise the provider, strict endpoint validation, credential-pattern filtering, no hydration/tool-history forwarding, scoped recall and an actual subprocess running a synthetic upstream API. They don't validate SP-Mem model output, real service networking, or complete Hermes integration. A full live integration and privacy evaluation is the next milestone.

The implementation was checked against the upstream Hermes provider ABC (`agent/memory_provider.py`, blob `5b4bd8bb802bf6e731159aaabb45ddb740179303`) and SP-Mem source (`8f1b15d776cb39062f43db1ec5f21fdf46fbe47c`). These are reference revisions, not a production compatibility guarantee.

Contributions welcome. Please use synthetic canaries in tests, include failure cases, and avoid attaching real transcripts, credentials or private artifacts to issues. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Research attribution

SP-Mem: Wenjie Wang, Wenhe Si, Xinyue Xu, Yue Xu. *What to Remember, What to Reveal: Privacy-Aware Memory for Conversational Agents* (2026), [arXiv:2608.16551](https://arxiv.org/abs/2608.16551). Original implementation and its license are maintained by the SP-Mem authors. This repository contains independent adapter code; it does not vendor the upstream source.

Hermes interface: [provider developer guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/memory-provider-plugin.md).
