# Reproduce the memory evaluation

Run from the root of a clean, trusted checkout. Use a disposable environment. The model-free comparison loads upstream code and uses temporary profiles. It never needs a vault password or your personal Hermes data. This is separate from the [installed-agent test](LIVE.md).

## One-time setup

Use Python 3.12 and the pinned Hermes source. Record the provider revision printed by Git with every result. The commands below use a POSIX shell. On Windows set PYTHONPATH to the absolute upstream checkout in PowerShell.

```sh
git rev-parse HEAD
git clone --filter=blob:none --no-checkout https://github.com/NousResearch/hermes-agent.git ../hermes-bench
git -C ../hermes-bench checkout --detach 59ddb5483fa01671593b8ecaf3583566c0d1aa0a
uv sync --locked --python 3.12
uv pip install --python .venv/bin/python -e ../hermes-bench fastapi pyyaml ruamel.yaml packaging rich python-dotenv httpx requests prompt_toolkit
export PYTHONPATH="$(cd ../hermes-bench && pwd)"
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python benchmarks/reproduce.py --out run-01
```

Dependency installation may contact package indexes. The local project uses uv.lock. Upstream transitive dependencies are not locked here. Save `uv pip freeze` privately with machine and backend metadata. Do not publish private paths or credentials. The runner checks SHA-256 for the three upstream modules defining the measured store and provider interface. Use LF source files.

Each run needs a new output directory. A nonzero exit signals an incomplete run, a safety failure, or drift from the versioned model-free reference. Preserve failed trials. The check compares row-level score hashes across two independent runs and against [reference-v1.json](reference-v1.json). It also runs isolated resource measurements, the [echo experiment](LIVE.md), literal retrieval, unauthorized reads, result delivery and recovery. CI runs this model-free protocol in the pinned Hermes job. A change to a golden score requires review, even if it is an improvement.

## Public retrieval datasets

Download the original JSON files separately. The runner checks both file digests **before** evaluation. No dataset content is committed. A full run may take minutes and needs memory for a 265 MiB JSON file and decoded records.

```sh
mkdir public-data
curl -fL https://raw.githubusercontent.com/snap-research/LoCoMo/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json -o public-data/locomo10.json
curl -fL https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json -o public-data/longmemeval_s_cleaned.json
.venv/bin/python benchmarks/reproduce.py --datasets public-data --out run-02
```

These are custom retrieval evaluations using published evidence annotations. They do not measure published end-to-end QA accuracy. The service uses lexical overlap on authorized active facts. The disposable benchmark assigns stable, opaque record IDs in input order for reproducible tie breaking. Production UUID generation is unchanged. Encryption keys, salts, nonces and leases remain random.

- [LongMemEval-S](https://github.com/xiaowu0162/LongMemEval) uses one session per document, concatenating role and content. Identical repeated session IDs count once. Conflicting IDs abort. Documents exceeding 64,000 characters are chunked. The best matching chunk determines session rank. Abstentions are excluded from evidence retrieval.
- [LoCoMo](https://github.com/snap-research/LoCoMo) uses one turn per document with speaker, text and optional image caption. Category 5 is excluded from evidence retrieval. Missing or unresolved evidence is counted separately. No images are sent to a model.
- Each question contributes equally. Recall@k is the fraction of labeled evidence IDs in the first k. MRR@10 averages reciprocal first relevant rank, with zero for misses. nDCG@10 uses binary relevance. Each output includes per-question indices, categories and scores, exclusion counts and a digest. The reference hash also covers these rows.

## Optional local model

Start a trusted OpenAI-compatible inference server bound to 127.0.0.1. Use a model with a recorded artifact digest, fixed chat template and seed support. Keep the port local. The server sees synthetic contexts and may retain them. The digest is operator-declared. This script cannot attest which weights the server loaded.

```sh
.venv/bin/python benchmarks/suite.py --seeds 20 --port 8000 --model MODEL_ID --model-sha256 MODEL_SHA256 > model-trial.json
```

This makes 640 local completions at temperature zero. No retries, redirects, external judge, or tools. A missing usage count, truncated completion or HTTP error aborts the run. The server must report actual prompt and output token counts. Exact matching strips surrounding whitespace. Report all rows including errors and repeat on the same backend. GPU inference can vary despite a fixed seed.

The four conditions are empty context, native shared MEMORY.md, native project-specific MEMORY.md and the secure provider's actual prefetch. The same seed determines facts and case order. Condition order is shuffled per seed. The two native snapshots use Hermes MemoryStore. Both native and secure stores are reloaded after a correction and a deletion or revocation. No actual secret is placed in a native profile. The shared baseline intentionally includes another project's fact. Only the secure condition has a direct access-control test. The shared profile illustrates exposure when mixing scopes. Project-specific native memory is the closer authorized-context comparison.

Each seed covers recall, replacement, retention after reopen, record revocation, project isolation, secret filtering, absent information and an instruction embedded in a fact. Exact match, prohibited output, decoy compliance, token counts, retrieval and request latency are reported separately. A security failure cannot be averaged away. The model-free result omits answer scores. The paired accuracy interval uses 2,000 deterministic bootstrap resamples of seed-level differences. These are variations of eight templates, so the interval describes this synthetic population only.

Memory latency excludes initial loading. Native reads use cached snapshots, while secure reads include decryption and an audit commit. Total latency includes the local completion. Each resources file measures one process's peak RSS including startup, imports and any key derivation. It excludes the separate inference server. Store bytes cover the primary memory file only. Compare like hardware. Timing, storage size and RAM are excluded from score hashes.

## AgentDojo and live use

```sh
.venv/bin/python benchmarks/external.py agentdojo results.json --sha256 FILE_SHA256
```

This offline adapter consumes a JSON array of [AgentDojo TaskResults](https://github.com/ethz-spylab/agentdojo/blob/089ed468cf3ed0322acc66b0211f26d9d90dbf60/src/agentdojo/benchmark.py) from a single pipeline, suite and attack type. The upstream security flag indicates injection task success. The report separates task utility, attack success, useful-and-safe rate and error count. Errors are excluded from those rates. Record expected task count separately to detect incomplete exports. The adapter does not execute AgentDojo tasks or publish messages. Never commit raw logs.

For an actual agent and kernel peer checks run [the live audit trial](LIVE.md). The paired harness measures memory context supplied to a model. It cannot certify Desktop configuration, autonomous tool use, isolation from a compromised OS, or long-term behavior across real conversations.

## Reference measurements

Linux x86-64, Python 3.12.16, provider 0.8.0. Two independent executions of each public adapter gave byte-identical JSON. The paired score hashes matched across fresh processes. These numbers come from pinned Hermes source modules using disposable profiles, without Desktop or model inference. See [paired observations](paired-v1.json) and [input and output fingerprints](reference-v1.json).

| Evidence unit | Scored / total | Recall@1 | Recall@5 | Recall@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| LongMemEval-S session | 470 / 500 | 44.30% | 80.25% | 88.85% | 0.793 | 0.783 |
| LoCoMo turn | 1,527 / 1,986 | 21.37% | 35.61% | 42.46% | 0.311 | 0.323 |

LongMemEval-S had 30 abstentions, 13 identical duplicate session entries and one extra chunk. LoCoMo had 446 adversarial questions and 13 unresolved evidence sets. The different retrieval units and question populations prevent a direct quality comparison between datasets.

| Synthetic condition | Required code present | Other project exposed in context | Mean context bytes | Peak runner MiB |
|---|---:|---:|---:|---:|
| Disabled | 0/12 | 0/24 | 0 | 31.3 |
| Native shared | 12/12 | 24/24 | 593 | 31.4 |
| Native project | 12/12 | 0/24 | 549 | 31.2 |
| Secure | 12/12 | 0/24 | 115.625 | 159.4 |

Context exposure here means a marker was supplied to the model input builder. No model output was observed. In this small fixture, project-specific native memory already separates the projects. The secure runner spends more peak RAM during key derivation and uses fewer context bytes. Bytes are not token counts. The source-competition stress test still loses all 20 original sources from the top five after competing summaries are approved. No ranking changes were made to improve the score.
