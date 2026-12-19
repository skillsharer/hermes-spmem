# Build only from trusted sources; installation may require network access.
# Runtime commands pin the built local image ID and never pull.
FROM python:3.12-slim
WORKDIR /opt/local-memory
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && mkdir -p /vault /run/local-memory /work
ENTRYPOINT ["/usr/local/bin/python", "-I", "-m", "local_memory.container_worker"]
