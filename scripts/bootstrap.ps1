<#
.SYNOPSIS
  Generates a local gitignored .env file with cryptographically random secrets.
  Does NOT overwrite an existing .env unless -Force is explicitly supplied.
#>
param(
  [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvPath = Join-Path $RepoRoot ".env"
$ExamplePath = Join-Path $RepoRoot ".env.example"

if ((Test-Path $EnvPath) -and -not $Force) {
  Write-Host ".env already exists at $EnvPath. Pass -Force to regenerate (destructive)." -ForegroundColor Yellow
  exit 1
}

function New-HexSecret([int]$Bytes = 32) {
  $buf = New-Object byte[] $Bytes
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  try {
    $rng.GetBytes($buf)
  } finally {
    $rng.Dispose()
  }
  return ($buf | ForEach-Object { $_.ToString("x2") }) -join ""
}

function New-FernetKey() {
  # Fernet key = URL-safe base64 encoding of 32 random bytes
  $buf = New-Object byte[] 32
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  try {
    $rng.GetBytes($buf)
  } finally {
    $rng.Dispose()
  }
  $b64 = [Convert]::ToBase64String($buf).Replace('+', '-').Replace('/', '_')
  return $b64
}

$DbPass = New-HexSecret 24
$SessionPepper = New-HexSecret 32
$CsrfSecret = New-HexSecret 32
$FernetKey = New-FernetKey
$AdminPass = New-HexSecret 16

$Content = Get-Content -Path $ExamplePath -Raw
$Content = $Content.Replace("CHANGE_ME_STRONG_DB_PASSWORD", $DbPass)
$Content = $Content.Replace("CHANGE_ME_RANDOM_HEX_32_BYTES", $SessionPepper, [System.StringComparison]::Ordinal)
# Replace second occurrence for CSRF_SECRET individually via regex
$Lines = $Content -split "`r?`n"
$Updated = foreach ($Line in $Lines) {
  if ($Line.StartsWith("CSRF_SECRET=")) {
    "CSRF_SECRET=$CsrfSecret"
  } elseif ($Line.StartsWith("ENCRYPTION_KEYS=")) {
    "ENCRYPTION_KEYS=v1:$FernetKey"
  } elseif ($Line.StartsWith("BOOTSTRAP_ADMIN_PASSWORD=")) {
    "BOOTSTRAP_ADMIN_PASSWORD=$AdminPass"
  } else {
    $Line
  }
}

$FinalText = ($Updated -join "`n") + "`n"
[System.IO.File]::WriteAllText($EnvPath, $FinalText, [System.Text.UTF8Encoding]::new($false))
Write-Host "Generated local .env with random secrets at $EnvPath (gitignored)." -ForegroundColor Green
Write-Host "Initial admin password stored in BOOTSTRAP_ADMIN_PASSWORD inside .env (never commit .env)." -ForegroundColor Cyan
