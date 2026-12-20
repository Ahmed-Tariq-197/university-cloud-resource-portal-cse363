# CSE363 Cloud Bonus — deployment teammate handoff

> **Deployment-status clarification:** The recorded Claude/Codex demo used a public ngrok HTTPS tunnel to the local Docker MCP service (`https://panda-mystified-earful.ngrok-free.dev/mcp`). This document describes the separate persistent EC2 + reverse-proxy deployment path; do not claim that this EC2 MCP deployment is live unless those steps are actually completed and verified.

## Persistent EC2 deployment path

The bonus adds one optional `mcp` container beside the existing `web` and `db` services. It reuses the same image and the application's existing Flask service layer. The MCP adapter contains no SQLAlchemy queries and never connects directly to PostgreSQL through its own SQL statements.

- Web application: existing Flask/Gunicorn service on the existing Compose network.
- MCP server: `bonus.mcp_server:application`, Streamable HTTP, internal port `8001`, MCP path `/mcp`.
- PostgreSQL: existing `db` service, internal port `5432`, still has no published host port.
- Host binding: `127.0.0.1:${MCP_HOST_PORT:-8001}:8001`; this is intentionally loopback-only.
- Public access for the recorded demo: ngrok provides the HTTPS edge on standard port 443 and forwards to the host loopback listener. For a persistent EC2 deployment, replace ngrok with the HTTPS reverse proxy described below.
- Health check: `python -m bonus.healthcheck` inside the MCP container (checks DB connectivity through the service layer and verifies that unauthenticated MCP access returns 401; no unauthenticated health URL is exposed).
- The agent in the web container calls `http://mcp:8001/mcp` over `portal-net`.

Editable architecture source: [`architecture/bonus_mcp_architecture.mmd`](architecture/bonus_mcp_architecture.mmd). Rendered diagram: [`architecture/bonus_mcp_architecture.svg`](architecture/bonus_mcp_architecture.svg).

## Required environment variables

| Variable | Required configuration | Notes |
|---|---|---|
| `MCP_JWT_SECRET` | Distinct random secret, at least 32 characters | Shared by `web` and `mcp`; used only for five-minute app-agent JWTs. Never commit it. |
| `MCP_API_TOKENS_JSON` | JSON object mapping opaque token strings to `{user_id, role, scopes}` | External Claude/Codex tokens. Tokens must be at least 32 ASCII characters. Each is revalidated against the current DB user/role/activity on every request. |
| `MCP_ALLOWED_HOSTS` | Include public hostname and hostname with `:*` | Example: `mcp.example.edu,mcp.example.edu:*,localhost:8001,localhost:*,127.0.0.1:*,mcp:8001`. Match the `Host` header forwarded by the proxy. |
| `MCP_ALLOWED_ORIGINS` | Comma-separated allowed browser origins; usually empty for Claude/Codex-only use | Do not set broad wildcard origins. |
| `MCP_PORT` | `8001` | Internal container listen port. |
| `MCP_INTERNAL_URL` | `http://mcp:8001/mcp` | Internal web-to-MCP URL; do not change to a public URL inside Compose. |
| `MCP_HOST_PORT` | `8001` | Host loopback port only. |
| `OPENAI_API_KEY` | API key for the built-in Agent's OpenAI-compatible provider | OpenAI key or Gemini API key when using Gemini's OpenAI-compatible endpoint. Secret; never commit. |
| `OPENAI_MODEL` | `gpt-4.1-mini` by default | Must match the selected provider and an enabled model. |
| `OPENAI_BASE_URL` | Optional | For Gemini compatibility mode: `https://generativelanguage.googleapis.com/v1beta/openai/`. |

The existing `SECRET_KEY`, database credentials, storage and AWS settings remain those of the core application. Do not replace them during bonus deployment.

## Compose operations

From the project root, with the existing `.env` and database present:

```powershell
docker compose config --quiet
docker compose up -d --build web mcp
docker compose ps
```

No migration or seeding is required. Do not remove volumes. The deployment operator should confirm that the `mcp` service is healthy and the host port is bound to `127.0.0.1`, not all interfaces.

For EC2 with the existing EBS override, keep the existing team deployment procedure and use:

```powershell
docker compose -f compose.yaml -f compose.ec2.yaml config --quiet
docker compose -f compose.yaml -f compose.ec2.yaml up -d --build web mcp
```

These commands are for local PowerShell only; on Amazon Linux, the operator may translate them to the shell available on the host. Preserve the existing safe EBS mount checks and do not alter the data volume.

## Reverse proxy and network rules

1. Point a dedicated hostname (example only: `mcp.example.edu`) to the EC2 public address.
2. Install/configure the team's approved reverse proxy and obtain a valid publicly trusted TLS certificate.
3. Listen publicly on standard HTTPS port `443`. Do not publish port `8001` in the security group or bind it to `0.0.0.0`.
4. Forward `/mcp` to `http://127.0.0.1:8001/mcp`, preserving the public `Host` header. Keep HTTP streaming enabled; disable response buffering for this location and allow a long read timeout.
5. Set `MCP_ALLOWED_HOSTS` to include both `mcp.example.edu` and `mcp.example.edu:*`; add the actual hostname, not this example. Recreate the `mcp` service after changing `.env`.
6. Keep PostgreSQL `5432` and MCP `8001` closed to the internet. Security-group ingress should be TCP 443 plus the team's approved administration access only. The core web host binding on port 80 must not be publicly reachable when the grading topology calls for 443 only; retain only the redirect/certificate path that the team explicitly needs.
7. The proxy must not require browser cookies or a second auth mechanism for `/mcp`; MCP clients send `Authorization: Bearer ...`.

Example Nginx location (the teammate must merge it into the existing HTTPS virtual host and validate the full config):

```nginx
location = /mcp {
    proxy_pass http://127.0.0.1:8001/mcp;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_buffering off;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}
```

The reverse proxy owns HTTPS termination. The MCP container remains HTTP-only on the private loopback interface. The SDK applies Host/Origin protection using `MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS`. No unauthenticated health route is exposed by this service.

## Authentication and per-user mapping

Every HTTP request reaching the MCP service requires `Authorization: Bearer <token>`. The Docker health probe runs inside the container, checks the database through the application service layer, and expects an unauthenticated probe to `/mcp` to receive 401; the server exposes no unauthenticated health URL.

- In-portal agent: signs a five-minute HS256 token for the currently logged-in user. The MCP server verifies signature, issuer, audience, expiry, role and scope, then checks that the account remains active and unchanged in the portal service layer.
- Claude and Codex: use independent opaque random tokens in `MCP_API_TOKENS_JSON`. Each token maps to one existing user ID and exact role. Student tokens may receive `portal:read` and `portal:write`; admin tokens are read-only (`portal:read`). The server rejects inactive users, role mismatches, password-change-required accounts, invalid scopes, missing tokens and invalid tokens.
- Do not create a token with a guessed user ID. Use an existing active student account. Token revocation: remove the token entry from `.env` and recreate `mcp`.
- Never log, screenshot, commit, or put a literal token in `config.toml`.

## External client configuration

### Claude custom remote connector

- URL: `https://<actual-public-domain>/mcp` (standard port 443, no `localhost`, private IP or custom public port).
- Authentication: fixed request header `Authorization` = `Bearer <Claude token>`.
- Add the connector in Claude settings, enable it in a conversation, and run a task that lists servers then checks a server time window.

### Codex MCP client

The team's Codex config should use the current token environment-variable pattern:

```toml
[mcp_servers.university_cloud_portal]
url = "https://<actual-public-domain>/mcp"
bearer_token_env_var = "PORTAL_MCP_TOKEN"
```

Set `PORTAL_MCP_TOKEN` in the Codex process environment; never place the token itself in TOML. Restart Codex, run `/mcp`, and confirm all five tools are visible. If the team cannot access Codex, use the approval-request template [`BONUS_TEACHING_TEAM_APPROVAL_REQUEST.md`](BONUS_TEACHING_TEAM_APPROVAL_REQUEST.md) and obtain written teaching-team approval for an alternative MCP client before claiming the portability criterion as met.

## Deployment verification checklist

- [ ] `docker compose ps` shows `db`, `web`, and `mcp` healthy.
- [ ] The MCP container health probe passes (`docker compose exec -T mcp python -m bonus.healthcheck`).
- [ ] Request to `/mcp` without Authorization returns HTTP 401.
- [ ] Request with a random invalid token returns HTTP 401.
- [ ] A valid mapped student token discovers all five tools.
- [ ] A valid student token reads inventory and only that student's bookings.
- [ ] The optional create/cancel test succeeds; the cancelled audit row is expected.
- [ ] In-app Agent discovers tools dynamically and completes a task with at least two chained calls.
- [ ] Claude connects to the same public `/mcp` endpoint with its own Bearer token.
- [ ] Codex connects to the same endpoint with `bearer_token_env_var` and `/mcp` lists the tools.
- [ ] Public TLS certificate is valid; public port 443 works; port 8001/5432 are not publicly reachable.
- [ ] No token, API key, JWT secret or database password is in Git, screenshots or demo recording.

## Known boundary

The portal's inventory remains simulated application data. This MCP integration does not provision, start, stop, or manage real EC2 instances. The deployment teammate is responsible for DNS, certificates, reverse-proxy setup, firewall/security groups, and successful public-client connection tests; those cannot be verified from the local source tree.

## Current client and SDK references

- Claude remote custom connectors: https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp
- Codex MCP configuration (`bearer_token_env_var` for Streamable HTTP): https://learn.chatgpt.com/docs/extend/mcp
- Official MCP Python SDK v2 documentation: https://py.sdk.modelcontextprotocol.io/

The application image uses Python 3.12, which satisfies the current MCP Python SDK v2 minimum of Python 3.11. Recheck provider documentation if the client UI or config schema changes before deployment.
