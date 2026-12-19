# Local Memory Engine

**v0.2.0 — experimental independent memory library.** The repository and
distribution keep their existing name until the maintainer renames them.
The Python package is `local_memory`.

A local-first memory engine that retains useful, approved knowledge instead of
a dossier about the person using it. Inspired by SP-Mem's separation of
knowledge and private values, but implemented independently. This is not a
fork, adapter, or reproduction of SP-Mem.

## Architecture

```mermaid
flowchart TD
    A[Conversation in caller memory] --> B[Input screening]
    B --> C[Optional local GGUF extraction]
    C --> D[Screened draft lessons in RAM]
    D --> E[Caller review and explicit approval]
    M[Manually authored lesson] --> E
    E --> F[Independent write screening]
    F --> G[Optional local embedding]
    G --> H[(SQLite: approved lessons and optional vectors)]
    Q[Recall query] --> R[Screening and lexical or semantic search]
    H --> R
    R --> S[Screened memory hits, untrusted reference data]
```

- **Zero required runtime dependencies:** Python standard library and SQLite.
- **No HTTP server, SDK for cloud APIs, SP-Mem checkout, subprocess bridge,
  Hermes plugin, Qdrant or Neo4j.** The core does not make network requests.
- Automatic *proposal* and semantic retrieval are optional, using existing
  local GGUF files through in-process llama.cpp inference.
- No exact-value mapping or hydration, no raw conversation history, no user
  dossier, no automatic persistence of model output.
- One database file per trust boundary. Plaintext approved lessons, optional
  embeddings, and minimal indexing metadata. File mode 0600 is enforced on
  POSIX; this is not encryption or authentication.
- Search ranks cosine similarity (token-count vectors by default; local model
  vectors if configured). Linear scan is intentional for small agent memories.
- Inspect and delete memories explicitly; exact normalized duplicates are
  ignored. Conflicting lessons are not silently merged or updated.

## Quick start

Python 3.10+; use a local virtual environment.

```bash
uv venv
uv pip install -e .
```

Install build dependencies beforehand if setup must also work offline.
No model download or external service is needed to use the core.

```python
from local_memory import MemoryStore

with MemoryStore("private/memory.db") as memory:
    # Explicitly approve a concise, non-sensitive, reusable lesson.
    saved = memory.remember(
        "Use bounded retries with exponential backoff",
        approved=True,
    )
    for hit in memory.search("bounded retries"):
        print(hit.memory.text, hit.score)

    # Review all stored content.
    print(memory.list())

    # Delete one approved entry if no longer useful.
    memory.forget(saved.id)
```

Choose a database path outside synced directories and source repositories; keep
its parent directory private and use encrypted storage. Use a separate database
for each independent agent or user. A profile-scope database is not an OS
security boundary.

### Optional: local model extraction and semantic retrieval

Install the extra once, outside your offline runtime if needed:

```bash
uv pip install -e '.[gguf]'
```

Obtain trusted chat and embedding GGUF files separately. The implementation uses
only explicit existing model files, never a remote model ID or a model download
function. An embedding model must return one pooled vector per input. The
optional package and native binaries must themselves be trusted.

```python
from local_memory import MemoryStore
from local_memory.models import GGUFEmbedder, GGUFExtractor

extractor = GGUFExtractor("/absolute/path/chat.gguf")
embedder = GGUFEmbedder("/absolute/path/embedding.gguf")

with MemoryStore("private/semantic.db", embedder=embedder) as memory:
    proposals = memory.propose(
        "Our service became slow when each request initialized a model.",
        "Initialize the model once and reuse it across requests.",
        extractor=extractor,
    )
    # Present proposals to the human for review. No writes have occurred.
    for lesson in proposals:
        print(lesson)
        if input("Store this lesson? [y/N] ").strip().lower() == "y":
            memory.remember(lesson, approved=True)

    hits = memory.search("reduce inference initialization overhead")
```

The example is a review workflow, not an instruction to feed unknown secrets to
an LLM. A rejected input raises `PrivacyError`; no draft is persisted.
The embedding model identity includes a SHA-256 digest of its model file and
context setting. Changing the embedding model requires a new database; retrieval
never silently compares incompatible vectors. On Apple Silicon, pass
`n_gpu_layers=-1` if your llama.cpp build supports Metal. The model path is not
stored in the database.

## Privacy and trust

This project implements **data minimization**, not guaranteed anonymization.
Regex screening and a local model can both miss sensitive information.
Only approve a lesson if you would be comfortable retaining it persistently.
A boolean approval is a caller contract, not proof of human consent. A hostile
caller can bypass it or modify files. Custom extractor/embedder implementations
are trusted code and must not contact external APIs.

Retrieved lessons can include misleading instructions. Treat them as untrusted
reference data; never blindly execute them or send them to a remote LLM.
The calling application may log raw conversations independently. Files are
not encrypted by this library and deleting a lesson is not guaranteed secure
erasure from backups, journals, snapshots, swap or SSD media. See SECURITY.md.

## Migration from v0.1

The adapter and its Hermes entry point are removed. v0.2 is a standalone Python
library, not a Hermes memory provider. No migration of old Qdrant data, Hermes
Markdown memories or sessions is attempted. They remain where they were.
Uninstall the old plugin and update the calling application separately.

## Development and evidence

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Tests cover explicit approval, privacy screening before and after extraction,
non-persistence of synthetic turn canaries, duplicate handling, restart,
retrieval, separation, permissions, deletion, embedding compatibility, and
the core workflow with Python socket/DNS creation blocked. A five-query
synthetic lexical retrieval smoke test is included; it is not a semantic
benchmark or a leakage bound. GGUF API tests use a synthetic model double;
real-model quality, performance and native-library network isolation remain
unverified. See SECURITY.md before considering production use.

## Attribution

The design is inspired by the separation of searchable and sensitive values in
[SP-Mem](https://github.com/Jensassss/SP-Mem), described in
[What to Remember, What to Reveal](https://arxiv.org/abs/2608.16551).
No SP-Mem source code or model artifacts are required or bundled.
