# CSE363 Cloud Bonus — ordered Windows PowerShell commands

These commands apply to the `university-cloud-resource-portal-main` project root. They do **not** delete volumes, reset the database, run migrations, seed accounts, or change the submitted core application data. The existing `.env` is preserved; only the bonus variables you deliberately set below are changed.

## 1. Open the project and confirm the tools

Extract the updated project ZIP, then open PowerShell in the extracted folder. The folder must contain `compose.yaml`, `Dockerfile`, and `app/`.

```powershell
Set-Location "C:\path\to\university-cloud-resource-portal-main"
if (-not (Test-Path ".\compose.yaml") -or -not (Test-Path ".\app")) { throw "Open PowerShell in the project root." }
docker version
docker compose version
```

Docker Desktop must be running. This bonus uses the same Python 3.12 image as the portal.

## 2. Create `.env` without overwriting existing settings

```powershell
if (-not (Test-Path ".\.env")) { Copy-Item ".\.env.example" ".\.env" }
notepad ".\.env"
```

Confirm the existing core variables `SECRET_KEY` and `POSTGRES_PASSWORD` are already real values, not placeholders. Keep the application's existing database/storage settings. For the in-portal Agent, set `OPENAI_API_KEY`, `OPENAI_MODEL`, and optionally `OPENAI_BASE_URL` for an OpenAI-compatible provider. The recorded demo used Gemini's OpenAI-compatible API: place the Gemini API key in `OPENAI_API_KEY`, set `OPENAI_BASE_URL` to `https://generativelanguage.googleapis.com/v1beta/openai/`, and set `OPENAI_MODEL` to a model enabled for that key. The provider/model choice is not graded; keep usage within a free tier or an explicitly approved budget. Do not paste any key into this document or commit `.env`.

Generate a separate random MCP signing secret if the example value is still present:

```powershell
function New-SecureHex([int]$ByteCount = 32) {
    $Bytes = New-Object byte[] $ByteCount
    $Rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $Rng.GetBytes($Bytes) } finally { $Rng.Dispose() }
    return ([System.BitConverter]::ToString($Bytes)).Replace("-", "").ToLowerInvariant()
}

$EnvPath = Join-Path (Get-Location) ".env"
$EnvText = [System.IO.File]::ReadAllText($EnvPath)
$McpSecretLine = ($EnvText -split "`r?`n" | Where-Object { $_ -match '^MCP_JWT_SECRET=' } | Select-Object -First 1)
$McpSecret = if ($McpSecretLine) { $McpSecretLine.Substring("MCP_JWT_SECRET=".Length) } else { "" }
if ($McpSecret.Length -lt 32 -or $McpSecret -match 'replace-with|change-me') {
    $McpSecret = New-SecureHex 48
    if ($EnvText -match '(?m)^MCP_JWT_SECRET=.*$') {
        $EnvText = [regex]::Replace($EnvText, '(?m)^MCP_JWT_SECRET=.*$', "MCP_JWT_SECRET=$McpSecret", 1)
    } else {
        $EnvText += "`r`nMCP_JWT_SECRET=$McpSecret`r`n"
    }
    [System.IO.File]::WriteAllText($EnvPath, $EnvText, [System.Text.UTF8Encoding]::new($false))
}
Write-Host "MCP signing secret is configured (value not displayed)."
```

Keep these bonus `.env` settings for the recorded ngrok demo unless you are following the separate persistent EC2 deployment runbook:

```text
MCP_API_TOKENS_JSON={}
MCP_INTERNAL_URL=http://mcp:8001/mcp
MCP_HOST_PORT=8001
MCP_ALLOWED_HOSTS=localhost:8001,localhost:*,127.0.0.1:8001,127.0.0.1:*,mcp:8001
MCP_ALLOWED_ORIGINS=
OPENAI_MODEL=<your-enabled-provider-model>
```

`MCP_API_TOKENS_JSON={}` is intentional until you create user-scoped Claude/Codex tokens in Step 6. Do not put an actual token in `config.toml` or source code.

## 3. Validate Compose and build/start only the application and MCP services

```powershell
docker compose config --quiet
docker compose up -d --build web mcp
docker compose ps
```

The existing `db` service is started automatically if needed. No database migration is required for this bonus: it adds no database tables or columns. Do **not** run `docker compose down -v`.

Expected containers: `web`, `mcp`, and `db`, with the database health check passing. MCP listens internally on `8001`; the host binding must show `127.0.0.1:8001`, not `0.0.0.0:8001`.

## 4. Health check and prove missing/invalid Bearer tokens are rejected

```powershell
docker compose exec -T mcp python -m bonus.healthcheck
```

Expected output begins with `healthy:`. This checks database connectivity through the portal service layer and confirms the MCP endpoint responds with HTTP 401 when no Bearer token is supplied. There is intentionally no unauthenticated health URL; every HTTP request reaching the MCP service requires authentication.

```powershell
$McpUrl = "http://127.0.0.1:8001/mcp"
$McpBody = '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

function Assert-McpUnauthorized([string]$Token) {
    $Headers = @{}
    if (-not [string]::IsNullOrWhiteSpace($Token)) { $Headers["Authorization"] = "Bearer $Token" }
    try {
        Invoke-WebRequest -Uri $McpUrl -Method Post -Headers $Headers -ContentType "application/json" -Body $McpBody -TimeoutSec 15 | Out-Null
        throw "FAIL: MCP accepted a request that should have returned HTTP 401."
    } catch {
        $StatusCode = 0
        if ($_.Exception.Response) { $StatusCode = [int]$_.Exception.Response.StatusCode }
        if ($StatusCode -ne 401) { throw "Expected HTTP 401; received HTTP $StatusCode. $($_.Exception.Message)" }
        Write-Host "PASS: rejected unauthenticated/invalid request with HTTP 401."
    }
}

Assert-McpUnauthorized ""
Assert-McpUnauthorized (New-SecureHex 32)
```

Expected: both requests report `PASS` and HTTP 401. This is the negative-authentication evidence required for the demo.

## 5. Find the student account ID to bind external client tokens

Use an existing active student account. This command lists IDs and roles, not password information:

```powershell
docker compose exec -T web python -c "from app import create_app; from app.models import User; app=create_app(); ctx=app.app_context(); ctx.push(); [print(str(u.id) + '\t' + u.email + '\t' + u.role + '\t' + str(u.is_active) + '\t' + str(u.must_change_password)) for u in User.query.order_by(User.id).all()]; ctx.pop()"
```

Choose an `is_active=True` account with role `student` and `must_change_password=False`. Accounts that still require a password change are not allowed to use MCP tools.

## 6. Create separate user-scoped tokens for Claude and Codex

The next block adds two new tokens to the JSON map without replacing any existing entries. Both tokens are scoped to the same active student account; the secrets are printed once so you can copy them into their respective client settings.

```powershell
$StudentUserId = 123  # REPLACE with the real student ID shown in Step 5.
if ($StudentUserId -le 0) { throw "Set StudentUserId to a real positive ID." }

function Set-DotEnvValue([string]$Name, [string]$Value) {
    $Path = Join-Path (Get-Location) ".env"
    $Lines = [System.Collections.Generic.List[string]]::new()
    foreach ($Line in [System.IO.File]::ReadAllLines($Path)) { $Lines.Add($Line) }
    $Prefix = $Name + "="
    $Found = $false
    for ($Index = 0; $Index -lt $Lines.Count; $Index++) {
        if ($Lines[$Index].StartsWith($Prefix, [System.StringComparison]::Ordinal)) {
            $Lines[$Index] = $Prefix + $Value
            $Found = $true
            break
        }
    }
    if (-not $Found) { $Lines.Add($Prefix + $Value) }
    [System.IO.File]::WriteAllLines($Path, $Lines, [System.Text.UTF8Encoding]::new($false))
}

$TokenJsonLine = (Get-Content ".\.env" | Where-Object { $_ -match '^MCP_API_TOKENS_JSON=' } | Select-Object -Last 1)
$ExistingJson = if ($TokenJsonLine) { $TokenJsonLine.Substring("MCP_API_TOKENS_JSON=".Length).Trim().Trim("'").Trim('"') } else { "{}" }
$ExistingObject = $ExistingJson | ConvertFrom-Json
$TokenMap = @{}
if ($ExistingObject -is [System.Collections.IDictionary]) {
    foreach ($Key in $ExistingObject.Keys) { $TokenMap[$Key] = $ExistingObject[$Key] }
} elseif ($null -ne $ExistingObject) {
    foreach ($Property in $ExistingObject.PSObject.Properties) { $TokenMap[$Property.Name] = $Property.Value }
}

$ClaudeToken = New-SecureHex 32
$CodexToken = New-SecureHex 32
$TokenMap[$ClaudeToken] = @{ user_id = $StudentUserId; role = "student"; scopes = @("portal:read", "portal:write") }
$TokenMap[$CodexToken] = @{ user_id = $StudentUserId; role = "student"; scopes = @("portal:read", "portal:write") }
$TokenJson = $TokenMap | ConvertTo-Json -Depth 6 -Compress
Set-DotEnvValue -Name "MCP_API_TOKENS_JSON" -Value ("'" + $TokenJson + "'")

Write-Host "Claude token (copy now; do not save in the repository): $ClaudeToken"
Write-Host "Codex token (copy now; do not save in the repository):  $CodexToken"
```

Recreate only the MCP container so it reloads the new token map:

```powershell
docker compose up -d --force-recreate mcp
docker compose ps mcp
```

## 7. Verify runtime tool discovery and real application data

Use either token for this read-only smoke test. It connects with the MCP Python SDK, fetches tools dynamically, reads the actual portal inventory, and reads bookings for the token's mapped student.

```powershell
docker compose exec -T -e "MCP_SMOKE_TOKEN=$ClaudeToken" mcp python -m bonus.smoke_test
```

Expected output includes:

```text
PASS: runtime tool discovery - cancel_my_booking, check_server_availability, create_booking_request, list_available_servers, list_my_bookings
PASS: read application inventory (... records returned)
PASS: read caller-scoped bookings (... records returned)
```

Optional write-path integration test:

```powershell
docker compose exec -T -e "MCP_SMOKE_TOKEN=$ClaudeToken" mcp python -m bonus.smoke_test --write-test
```

This deliberately creates a future booking request and cancels it immediately through the MCP tools. It leaves one `cancelled` booking and its status-history audit event in the database. Run it only when you are comfortable adding that test record. If cancellation reports a failure, the script prints the booking ID so you can cancel it from the portal's **My Bookings** page.

## 8. Verify the in-portal AI Agent

Set the provider variables in `.env` using Notepad (never paste a key into a command that will be saved in shell history), then restart the web container. For the recorded Gemini configuration, use the OpenAI-compatible URL and model enabled for your key:

```powershell
notepad ".\.env"
docker compose up -d --force-recreate web
docker compose logs --tail 80 web mcp
```

Sign in as a student, open **AI Assistant**, and ask a task that genuinely needs chained calls, for example: “Find available servers with at least 8 CPU cores, then check whether the first matching server is free for [a specific future UTC time window].” Observe at least two different tool calls in the trace. For a booking request demo, give a specific future UTC window and purpose; do not ask the assistant to guess missing dates.

## 9. Expose the MCP endpoint through the verified ngrok HTTPS tunnel

The recorded demo used this public endpoint on standard HTTPS port 443: `https://panda-mystified-earful.ngrok-free.dev/mcp`. The local MCP service remains bound to `127.0.0.1:8001`; ngrok forwards HTTPS traffic to that loopback listener. Keep the ngrok terminal running during Claude/Codex use. If your ngrok URL differs, update both external clients with the new `/mcp` URL.

If the tunnel is not running, start it in a separate PowerShell window:

```powershell
ngrok http --host-header=rewrite 127.0.0.1:8001
```

Do not use localhost in Claude or Codex. Configure both clients with the public HTTPS URL, not the local MCP URL. A persistent EC2 reverse-proxy deployment is a separate optional path documented in `BONUS_DEPLOYMENT_HANDOFF.md`.

- **Claude:** add a custom remote MCP connector. Set the endpoint URL to `https://panda-mystified-earful.ngrok-free.dev/mcp` (or the active tunnel URL if it has changed). Choose API-key/fixed-credential authentication and configure it to send the `Authorization` header with the Bearer scheme; enter the Claude token as the credential (Claude's “Authorization: Bearer” option adds the prefix). Enable the connector in a conversation and ask it to list the available portal servers.
- **Codex:** set the Codex token as a user environment variable and put only the variable name in the config file:

```powershell
[Environment]::SetEnvironmentVariable("PORTAL_MCP_TOKEN", $CodexToken, "User")
$env:PORTAL_MCP_TOKEN = $CodexToken
$CodexDirectory = Join-Path $HOME ".codex"
New-Item -ItemType Directory -Path $CodexDirectory -Force | Out-Null
notepad (Join-Path $CodexDirectory "config.toml")
```

Add this snippet to `%USERPROFILE%\.codex\config.toml`, replacing only the URL with the active ngrok HTTPS address:

```toml
[mcp_servers.university_cloud_portal]
url = "https://panda-mystified-earful.ngrok-free.dev/mcp"
bearer_token_env_var = "PORTAL_MCP_TOKEN"
```

Launch Codex from the same PowerShell window with `codex` so the current `$env:PORTAL_MCP_TOKEN` is inherited, or fully restart the client after setting the User environment variable. Then run `/mcp` and confirm the five tools are listed. Never put the token literal in `config.toml`.

## 10. Final local checks and useful diagnostics

```powershell
docker compose ps
docker compose logs --tail 100 mcp
docker compose logs --tail 100 web
docker compose exec -T mcp python -m bonus.healthcheck
```

Troubleshooting:

- **MCP exits immediately:** check that `MCP_JWT_SECRET` is a new random value of at least 32 characters and `MCP_API_TOKENS_JSON` is valid JSON.
- **HTTP 401 for a configured token:** confirm token map user ID/role match a currently active student; verify scopes include `portal:read` and `portal:write`; recreate `mcp` after editing `.env`.
- **HTTP 421 / invalid Host header remotely:** use the `--host-header=rewrite` option so the MCP server receives an allowed local Host header; for a direct custom-domain reverse proxy, add the public hostname and its `:*` form to `MCP_ALLOWED_HOSTS`.
- **Public connector cannot connect:** use HTTPS on port 443 at `/mcp`; confirm that the ngrok tunnel is running, the URL is current, `/mcp` is included, and port 8001 is still only bound to loopback.
- **Agent says provider is not configured:** set `OPENAI_API_KEY` (and the matching `OPENAI_BASE_URL`/`OPENAI_MODEL` where applicable) in `.env` and recreate `web`.
- **No data returned:** confirm the portal database already contains the existing server rows and the mapped user is active. This bonus intentionally does not run the existing seed command or alter the database schema.

Do not run `docker compose down -v`, delete volumes, run `flask portal seed` against the existing database, or expose PostgreSQL/MCP ports to the internet.
