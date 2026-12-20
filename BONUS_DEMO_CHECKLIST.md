# CSE363 Cloud Bonus — demo checklist

## Recorded demonstration

The project team recorded the required four-part demonstration: the in-app Agent multi-step workflow, Claude connector, Codex MCP tool use, and an invalid/missing-token HTTP 401 rejection.

[Watch the recorded CSE363 demo](https://youtu.be/7406WFGlz50).

The verified external endpoint used in that recording was `https://panda-mystified-earful.ngrok-free.dev/mcp`. It is available only while the corresponding ngrok tunnel is running.

Use this checklist after the application and MCP server have been deployed. The demo should show the same MCP server being used by the portal's Agent, Claude, and Codex (or an alternative explicitly approved by the teaching team), plus a rejected unauthenticated request.

## Before recording

- [ ] The `web`, `mcp`, and `db` Compose services are healthy.
- [ ] The ngrok public endpoint is reachable at `https://panda-mystified-earful.ngrok-free.dev/mcp` on standard HTTPS port 443 while the tunnel is running.
- [ ] The ngrok tunnel forwards `/mcp` to the loopback-only MCP service (run `ngrok http --host-header=rewrite 127.0.0.1:8001`).
- [ ] For the ngrok demo, use `--host-header=rewrite` so the MCP service receives an allowed local Host header. A direct custom-domain reverse proxy instead needs the public hostname and its `:*` form in `MCP_ALLOWED_HOSTS`.
- [ ] At least one active student account is used for the student-scoped demo token.
- [ ] The local PowerShell smoke test has discovered the five tools and read portal inventory and the mapped user's own bookings.
- [x] Codex MCP client access was confirmed; the recorded demonstration uses Codex, so no alternative-client approval was needed.
- [ ] Close or hide `.env`, terminal history containing tokens, browser developer tools, password managers, and any screen showing API keys.

## Demo sequence

### 1. Portal's own AI Agent — mandatory

- [ ] Sign in to the portal as an active student who has completed any required first-login password change.
- [ ] Open **AI Assistant**.
- [ ] Ask a read-only multi-step task that requires chaining, for example:

  > Find available servers with at least 8 CPU cores and 16 GB RAM. Then check whether the first matching server is available for a future 30-minute window on [specific date] from [time] to [time] UTC.

- [ ] Show the assistant's response and the tool-call trace. It should visibly show at least `list_available_servers` followed by `check_server_availability`.
- [ ] Explain that the Agent fetched tool definitions from `tools/list` at runtime; the Agent's tool catalogue is not hard-coded.
- [ ] State clearly that portal inventory is simulated data and does not provision or modify real EC2 instances.

### 2. Claude custom remote connector — mandatory

- [ ] In Claude, show the configured connector name and public `/mcp` URL, without opening or displaying the saved token.
- [ ] Show that the connector is enabled and connected.
- [ ] Ask Claude to list available portal servers and then check a selected server's availability for a specific future UTC time window.
- [ ] Show the tool use/result. Confirm Claude is using the same deployed MCP server, not a separate local server.

### 3. Codex MCP client — mandatory unless approved alternative

- [ ] Start Codex with `PORTAL_MCP_TOKEN` present in its process environment.
- [ ] Run `/mcp` and show that `university_cloud_portal` is connected and the tools are listed.
- [ ] Ask Codex to list the available portal servers and check one server's availability for a future UTC time window.
- [ ] Do not show the token value in the terminal or configuration file.
- [ ] If Codex cannot be used, show the teaching team's written approval for the named alternative MCP client and demonstrate that client against the same endpoint. Do not claim Codex compatibility was tested.

### 4. Rejected authentication — mandatory

- [ ] From PowerShell, send an MCP `tools/list` request without an `Authorization` header and show HTTP 401.
- [ ] Repeat with a random invalid Bearer token and show HTTP 401.
- [ ] Use the commands in `BONUS_POWERSHELL_COMMANDS.md`, Step 4. The output should show only status codes, not a valid token.

### 5. Finish and explain the architecture

- [ ] Briefly point to `architecture/bonus_mcp_architecture.svg` and explain the path: clients → ngrok HTTPS tunnel → authenticated MCP server → existing application service layer → private PostgreSQL.
- [ ] Explain that the MCP server calls existing application services; it does not connect directly to PostgreSQL.
- [ ] Explain how each opaque external token maps to one active portal user and role, and how student booking tools are scoped to that user.
- [ ] Confirm PostgreSQL port 5432 and MCP port 8001 are not publicly exposed; only HTTPS 443 (plus approved administrative access) is allowed by the deployment firewall.

## Evidence and recording safety

- Keep visible tool names and success/failure statuses where useful, but hide all Bearer tokens, JWTs, `MCP_JWT_SECRET`, `OPENAI_API_KEY`, database passwords, session cookies, and personal account details.
- Do not record the `.env` contents or `MCP_API_TOKENS_JSON` value.
- Avoid running the optional create/cancel smoke test during the demo unless the team has agreed that a cancelled test booking and its audit-history row may remain in the database.
- The source ZIP and this checklist are preparation materials; they are not a substitute for an actual deployed demo video if the teaching team requires one.
