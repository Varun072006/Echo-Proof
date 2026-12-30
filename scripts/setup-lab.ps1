<#
.SYNOPSIS
  Prepares local gitignored lab secrets (lab/secrets/webhook_token, lab/secrets/alertmanager.yml)
  and ensures LAB_CONTROLLER_TOKEN / LAB_INTERNAL_CONTROL_TOKEN exist in local .env.
  Requires the default Compose stack (api/postgres/proxy) to be running and bootstrapped.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvPath = Join-Path $RepoRoot ".env"
$LabSecretsDir = Join-Path $RepoRoot "lab\secrets"

if (-not (Test-Path $EnvPath)) {
  throw ".env not found. Run .\scripts\bootstrap.ps1 first."
}

New-Item -ItemType Directory -Path $LabSecretsDir -Force | Out-Null

function New-Hex([int]$Bytes = 24) {
  $buf = New-Object byte[] $Bytes
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  try { $rng.GetBytes($buf) } finally { $rng.Dispose() }
  return ($buf | ForEach-Object { $_.ToString("x2") }) -join ""
}

$envLines = Get-Content $EnvPath
$envMap = @{}
foreach ($l in $envLines) {
  if ($l -match '^([^#][^=]*)=(.*)$') { $envMap[$matches[1].Trim()] = $matches[2].Trim() }
}

$appendLines = @()
if (-not $envMap.ContainsKey("LAB_CONTROLLER_TOKEN")) {
  $tok = New-Hex 24
  $appendLines += "LAB_CONTROLLER_TOKEN=$tok"
  $envMap["LAB_CONTROLLER_TOKEN"] = $tok
}
if (-not $envMap.ContainsKey("LAB_INTERNAL_CONTROL_TOKEN")) {
  $tok = New-Hex 24
  $appendLines += "LAB_INTERNAL_CONTROL_TOKEN=$tok"
  $envMap["LAB_INTERNAL_CONTROL_TOKEN"] = $tok
}
if ($appendLines.Count -gt 0) {
  Add-Content -Path $EnvPath -Value ("`n" + ($appendLines -join "`n") + "`n")
  Write-Host "Added LAB_CONTROLLER_TOKEN and LAB_INTERNAL_CONTROL_TOKEN to local .env." -ForegroundColor Green
}

$port = if ($envMap.ContainsKey("PUBLIC_PROXY_PORT")) { $envMap["PUBLIC_PROXY_PORT"] } else { "8080" }
$env:SETUP_BASE_URL = "http://127.0.0.1:$port"
$env:SETUP_EMAIL = $envMap["BOOTSTRAP_ADMIN_EMAIL"]
$env:SETUP_PASSWORD = $envMap["BOOTSTRAP_ADMIN_PASSWORD"]
$env:SETUP_SECRETS_DIR = $LabSecretsDir

Push-Location (Join-Path $RepoRoot "backend")
try {
  $pyScript = @'
import os, pathlib, httpx

base = os.environ["SETUP_BASE_URL"]
secrets_dir = pathlib.Path(os.environ["SETUP_SECRETS_DIR"])
with httpx.Client(base_url=base, timeout=15.0) as c:
    r = c.post(
        "/api/v1/auth/login",
        json={"email": os.environ["SETUP_EMAIL"], "password": os.environ["SETUP_PASSWORD"]},
        headers={"Origin": base},
    )
    r.raise_for_status()
    csrf = r.json()["csrf_token"]
    headers = {"Origin": base, "X-CSRF-Token": csrf}

    existing = {i["name"]: i for i in c.get("/api/v1/integrations?limit=100").json()["items"]}
    for name, itype, url in [
        ("Lab Prometheus", "PROMETHEUS", "http://prometheus:9090"),
        ("Lab Loki", "LOKI", "http://loki:3100"),
        ("Lab Jaeger", "JAEGER", "http://jaeger:16686"),
    ]:
        if name not in existing:
            cr = c.post(
                "/api/v1/integrations",
                json={"name": name, "integration_type": itype, "base_url": url},
                headers=headers,
            )
            cr.raise_for_status()
            print(f"Created integration: {name} ({cr.json()['id']})")
        else:
            print(f"Integration exists: {name} ({existing[name]['id']})")

    am_name = "Lab Alertmanager"
    am_id_file = secrets_dir / "alertmanager_integration_id"
    tok_file = secrets_dir / "webhook_token"
    if am_name not in existing or not tok_file.exists():
        if am_name in existing:
            am_name = "Lab Alertmanager " + os.urandom(2).hex()
        cr = c.post(
            "/api/v1/integrations",
            json={"name": am_name, "integration_type": "ALERTMANAGER"},
            headers=headers,
        )
        cr.raise_for_status()
        body = cr.json()
        am_id = body["id"]
        tok = body["webhook_bearer_token"]
        am_id_file.write_text(am_id, encoding="utf-8")
        tok_file.write_text(tok, encoding="utf-8")
        print(f"Created Alertmanager integration: {am_name} ({am_id}); token written to lab/secrets/webhook_token")
    else:
        am_id = existing[am_name]["id"]
        am_id_file.write_text(am_id, encoding="utf-8")
        print(f"Reusing Alertmanager integration: {am_name} ({am_id})")

    am_cfg = f"""global:
  resolve_timeout: 30s

route:
  receiver: echoproof
  group_by: ['alertname', 'service', 'env']
  group_wait: 5s
  group_interval: 10s
  repeat_interval: 1m

receivers:
  - name: echoproof
    webhook_configs:
      - url: http://api:8000/api/v1/webhooks/alertmanager/{am_id}
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials_file: /etc/alertmanager/webhook_token
"""
    (secrets_dir / "alertmanager.yml").write_text(am_cfg, encoding="utf-8")
    print("Wrote lab/secrets/alertmanager.yml (gitignored)")
    c.post("/api/v1/auth/logout", headers=headers)
'@
  $pyScript | uv run python -
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}
