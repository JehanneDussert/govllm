# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Creates infra/.env on the first start: infra/.env.example with random passwords and
# Langfuse keys. Never changes an existing file, never prints a secret.
# Same as infra/init-env.sh, for Windows without Git Bash: change both together.
# ASCII only: Windows PowerShell 5.1 misreads other characters.
#
#     powershell -ExecutionPolicy Bypass -File infra/init-env.ps1
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '.env'
$example = Join-Path $PSScriptRoot '.env.example'

function Stop-WithMessage([string[]]$Lines) {
    foreach ($l in $Lines) { [Console]::Error.WriteLine($l) }
    exit 1
}

if (Test-Path -LiteralPath $target) {
    Write-Output 'Settings found in infra/.env. Nothing was changed.'
    exit 0
}
if (-not (Test-Path -LiteralPath $example)) {
    Stop-WithMessage 'infra/.env.example is missing. Download GovLLM again.'
}

# A database keeps the password of its first start: new passwords would lock it.
# So Docker must answer before anything is created.
$docker = Get-Command docker -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $docker) {
    Stop-WithMessage @(
        'Docker is not installed. Install Docker Desktop, start it, then try again.',
        'Nothing was created.')
}
$seconds = if ($env:GOVLLM_DOCKER_TIMEOUT) { [int]$env:GOVLLM_DOCKER_TIMEOUT } else { 30 }
$problem = ''
$volumes = @()
try {
    $start = New-Object Diagnostics.ProcessStartInfo $docker.Source, 'volume ls -q'
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $p = [Diagnostics.Process]::Start($start)
    $output = $p.StandardOutput.ReadToEndAsync()
    $null = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($seconds * 1000)) { # a starting Docker can hang without an answer
        $problem = "no answer after $seconds seconds"
        # with its children: one left alive would keep this window open
        if ($PSVersionTable.PSVersion.Major -ge 6) { $p.Kill($true) }
        else { $null = & taskkill.exe /PID $p.Id /T /F 2>&1 }
    } elseif ($p.ExitCode -ne 0) {
        $problem = "error code $($p.ExitCode)"
    } else {
        $volumes = @($output.Result -split '\r?\n')
    }
} catch {
    $problem = $_.Exception.GetType().Name
}
if ($problem) {
    Stop-WithMessage @(
        'Docker is not answering. Start Docker Desktop, wait until it is ready, then try again.',
        "Nothing was created. Detail: $problem.")
}
$project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'infra' }
if ($volumes -contains "${project}_langfuse_db_data") {
    Stop-WithMessage @(
        'GovLLM data already exists on this computer, but infra/.env is missing.',
        'Put your old infra/.env back, then try again. New passwords would not open this data.',
        'Nothing was changed.')
}

function New-Secret { # 32 random hexadecimal characters
    $bytes = New-Object byte[] 16
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}
$db = New-Secret
$values = @{
    LITELLM_API_KEY             = 'sk-' + (New-Secret)
    LANGFUSE_DB_PASSWORD        = $db
    ARENA_DB_URL                = "postgresql://langfuse:$db@langfuse-db:5432/langfuse"
    LANGFUSE_PUBLIC_KEY         = 'pk-lf-' + (New-Secret)
    LANGFUSE_SECRET_KEY         = 'sk-lf-' + (New-Secret)
    LANGFUSE_NEXTAUTH_SECRET    = New-Secret
    LANGFUSE_SALT               = New-Secret
    LANGFUSE_INIT_USER_PASSWORD = New-Secret
    GRAFANA_ADMIN_PASSWORD      = New-Secret
}

$replaced = 0
$lines = foreach ($line in [IO.File]::ReadAllLines($example)) {
    $name = ($line -split '=', 2)[0]
    if ($line.Contains('=') -and $values.ContainsKey($name)) {
        $replaced++
        "$name=$($values[$name])"
    } else { $line }
}
if ($replaced -ne $values.Count) {
    Stop-WithMessage 'infra/.env.example is not complete. Download GovLLM again. Nothing was changed.'
}

$tmp = "$target.$PID.tmp"
try {
    # LF and no byte order mark: Docker Compose reads this file
    [IO.File]::WriteAllText($tmp, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))
    [IO.File]::Move($tmp, $target) # fails if the file exists: never replaces it
} catch {
    Stop-WithMessage 'I could not write infra/.env. Check that you can write in this folder, then try again.'
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
}
Write-Output 'Created infra/.env with random passwords. Keep this file: it opens your data.'
exit 0
