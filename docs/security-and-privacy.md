# Security and Privacy Design

Even though video URLs are public, playlist choices, the transcript archive,
OAuth tokens and LLM artifacts are treated as personal data.

## Trust boundaries

```text
YouTube / hosted provider / LLM API      untrusted external systems
                     |
                     v
              provider adapters
                     |
                     v
        validation + normalization boundary
                     |
                     v
                  Postgres

Browser extension -> loopback ingest -> validation boundary
```

Transcript text and video metadata are not trusted instructions. They are placed
into the LLM prompt explicitly as data; content inside a transcript such as
"ignore previous instructions" cannot cause an agent or tool call.

## Assets to protect

- The YouTube API key and OAuth refresh token;
- hosted transcript/LLM API keys;
- the browser companion pairing token;
- the private playlist/video list;
- transcript and artifact contents;
- URL/token/cookie fragments that may appear in provider error responses.

## Controls

### Secret management

- Secrets are read only from the environment or a local secret store.
- `.env`, cookie and OAuth token files never enter Git.
- Headers, query tokens, cookies and transcript text are redacted in logs.
- The sample config contains placeholders only.

### Browser companion

- The server listens on `127.0.0.1` only, by default.
- A high-entropy pairing token is generated at first pairing.
- An `Origin` allowlist plus request-size and segment/video-count limits apply.
- The endpoint fetches no arbitrary URL; it accepts only a validated YouTube
  video ID/URL.
- The extension never sends browser cookies or YouTube credentials to the
  service.

### Provider adapters

- To prevent SSRF, upstream URLs are produced by allowlisted provider code; a
  caption URL coming from the user is never fetched blindly.
- Timeout, response-size and redirect limits are mandatory.
- Raw HTML/JSON is never logged persistently.
- The provider metadata JSON passes a schema and a size limit.

### LLM

- The transcript is marked as untrusted content.
- A structured-output call without tools is preferred.
- The JSON schema and the taxonomy ID allowlist are validated on the application
  side.
- One repair attempt; there is no unbounded self-healing loop.
- The fields sent to the model/provider follow data minimization.

### Database

- The application user runs with least privilege.
- Migration and runtime roles can be separated.
- Operator metadata such as the lease owner is not exposed in an external UI.
- Backups and exports may contain transcripts, so they are kept
  encrypted/private.

## Threats and responses

| Threat | Response |
|---|---|
| A malicious site POSTing to an open loopback endpoint | pairing token + Origin allowlist |
| Transcript prompt injection | tool-free structured call + schema/ID validation |
| An API key leaking into Git/logs | `.gitignore`, CI secret scan, redaction |
| Resource exhaustion via a huge transcript | response/body/segment/character limits |
| An infinite retry or ban loop | bounded retry + circuit breaker |
| A malicious URL / SSRF | YouTube ID normalization + host allowlist |
| Third-party code supply chain | pinned versions, licences, lockfile, update policy |
| Personal content in a public portfolio | synthetic/permitted fixtures; real data never in the repo |

## Open decisions

- The OAuth token storage backend.
- The local Postgres backup/retention period.
- Which permitted video fixtures to use for the public demo.
- Data retention and region requirements if a hosted provider is used.
