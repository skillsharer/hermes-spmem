# Contributing

Keep the core offline, dependency-light, and independent of agent frameworks.
Prefer small, tested changes with clear data-flow and privacy boundaries.

- Run `PYTHONPATH=src python -m unittest discover -s tests -v`.
- Use invented examples and synthetic canaries only.
- Do not add a remote endpoint, hidden telemetry, raw transcript storage or
  persistent exact private-value mappings.
- Document decisions and measurement limits, and add failure-path tests.
- Keep optional model code separate from the core storage and retrieval API.
