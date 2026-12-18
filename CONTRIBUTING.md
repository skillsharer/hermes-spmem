# Contributing

Use Python 3.10+ for the adapter and the upstream supported version for SP-Mem. Run `PYTHONPATH=src python -m unittest discover -s tests -v` before submitting a pull request. Keep the provider independent from SP-Mem's heavy dependencies, bind configuration to the Hermes profile, and never log raw prompts or memory payloads. Use synthetic data in fixtures and document any new data flow or persistence path. New integrations should include failure, scope isolation and privacy regression tests. Do not claim a security guarantee from a prompt or regex alone.
