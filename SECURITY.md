# Security policy

## Research preview

Only use synthetic or non-sensitive data. This adapter does not provide a security boundary or guarantee anonymization. Report vulnerabilities privately through GitHub's private vulnerability reporting if enabled; otherwise open an issue asking for a private contact without including sensitive details.

## Threat model

The adapter reduces accidental long-term retention from the provider's own memory path. It trusts the installed Hermes runtime, the upstream SP-Mem Python checkout, the operating system, the local chat and embedding services, and the Qdrant administrator. It does not defend against an adversarial host or compromised local services. Its input screen and extraction prompt are heuristics, not security enforcement. The Qdrant collection can contain private facts, injections and potentially invertible embeddings. Collection names and scope filters are not access control.

Raw completed turn text passes through process memory and stdin and into the local SP-Mem model. No tool history is intentionally forwarded. Upstream history/mapping SQLite is in-memory and the worker exits after each call; swap, core dumps, model logs, vector storage and filesystem snapshots may still retain information. The worker has the same OS identity as Hermes and is not sandboxed. Hermes' native session store and tools are outside the adapter. Never hand a credential to an agent to test this plugin; use synthetic canaries.

## Before a production release

- Run real end-to-end integration tests against pinned Hermes/SP-Mem versions and local services.
- Evaluate leakage and utility with an adversarial benchmark, including indirect identifiers, private source text, and multilingual data.
- Address native session retention, service logs, memory deletion and authenticated storage isolation.
- Add independently enforced data classification and sandboxing; review all upstream network routes and dependencies.
