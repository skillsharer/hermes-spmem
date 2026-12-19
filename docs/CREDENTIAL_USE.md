# Optional one-use credential check

Leave this off for local-only memory. The default service has no credential transport. Enabling this feature lets a task trigger **one HTTPS GET per lease** to an owner-selected route. The endpoint receives the actual bearer token. The request contains no memory excerpts, task text or model-supplied parameters. The task receives only a status.

## Synthetic example

Start the [trial service](QUICKSTART.md) with `--enable-credential-use` appended to the serve command. Use the owner CLI to submit each JSON object separately on stdin, replacing IDs from previous responses and the example task UID. Use a fresh lease. The reserved example destination cannot authenticate and should yield unavailable. Use fake values only. Owner input and responses can expose plaintext in terminal history or logs.

```json
{"action":"put","namespace":"private","kind":"secret","content":"synthetic-only"}
```

```json
{"action":"register_credential_operation","namespace":"ops","secret_id":"SECRET_ID","url":"https://example.invalid/status"}
```

```json
{"action":"grant","principal":1001,"task":"orchid","scopes":["demo"],"actions":["read","search","use_credential"],"credential_operation_id":"OPERATION_ID","ttl":300}
```

Connect as in the trial. The Hermes tool `secure_memory_use_credential` takes no arguments. The operation ID authorizes this exact use independently of the demo read scope. A read grant alone cannot invoke it. To disable future use submit `{"action":"review","id":"OPERATION_ID","decision":"revoke"}` as owner. Revoking the secret also blocks subsequent attempts. Revocation cannot recall a request already sent.

## What the status means

- `accepted` means HTTP 2xx. A public route might return success for any token.
- `rejected` means HTTP 401 or 403.
- `unavailable` covers other responses and transport failures. No redirects are followed. No body or headers are returned.

Only fixed HTTPS paths on port 443 are supported. Choose a trusted, read-only route. The service records the attempt and outcome in its encrypted audit. Failure consumes the attempt too. A timeout does not prove that the endpoint received nothing. The synchronous request can delay other clients, and the four-second socket timeout does not bound total time including DNS.

A prompt injection can spend the grant. Trust in the owner, endpoint, TLS roots and running OS is required. Root can inspect unlocked process memory. Keep the offline container disconnected. No real credentials or external endpoints are needed for the mocked tests.
