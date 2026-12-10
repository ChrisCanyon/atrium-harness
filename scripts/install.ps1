param(
    [string]$HomePath,
    [string]$Python = 'python',
    [string[]]$QueueModes = @('tools-coding'),
    [switch]$GmailReadStatus,
    [switch]$ReplaceLegacy
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (-not $HomePath) { $HomePath = if ($env:ATRIUM_OPENCHAMBER_HOME) { $env:ATRIUM_OPENCHAMBER_HOME } else { Join-Path $env:LOCALAPPDATA 'Atrium/OpenChamber' } }
$pythonPath = (Get-Command $Python -ErrorAction Stop).Source
foreach ($mode in $QueueModes) { if ($mode -notmatch '^[A-Za-z][A-Za-z0-9_-]{0,99}$') { throw 'Invalid queue mode ID.' } }
$custom = Join-Path $HomePath 'custom'
$plugins = Join-Path $HomePath '.config/opencode/plugins'
New-Item -ItemType Directory -Force $custom,$plugins | Out-Null
$plan = @(@{name='work-queue';file='work-queue.js'})
if ($GmailReadStatus) { $plan += @{name='gmail-read-status';file='gmail-read-status.js'} }
foreach ($item in $plan) {
    $target = Join-Path $plugins $item.file
    if ((Test-Path $target) -and (Get-Content $target -Raw) -notmatch '^// Managed by atrium-harness') {
        if (-not $ReplaceLegacy) { throw "Existing plugin $($item.file) is not managed by this installer. Review it, then use -ReplaceLegacy." }
        $backup = Join-Path $custom ($item.file + '.before-harness')
        if (-not (Test-Path $backup)) { Copy-Item -LiteralPath $target -Destination $backup }
    }
}
$settingsPath = Join-Path $custom 'harness.json'
$settings = if (Test-Path $settingsPath) { Get-Content $settingsPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
$settings | Add-Member NoteProperty python $pythonPath -Force
$settings | Add-Member NoteProperty queueModes @($QueueModes) -Force
[IO.File]::WriteAllText($settingsPath, ($settings|ConvertTo-Json -Depth 20), [Text.UTF8Encoding]::new($false))
foreach ($item in $plan) {
    $uri = ([Uri](Join-Path $root ('plugins/' + $item.file))).AbsoluteUri
    $content = "// Managed by atrium-harness; optional integration.`nexport { default } from " + ($uri|ConvertTo-Json -Compress) + ";`n"
    [IO.File]::WriteAllText((Join-Path $plugins $item.file), $content, [Text.UTF8Encoding]::new($false))
}
Write-Output 'Harness plugins installed. Existing project modes and secrets were not copied. OpenCode reloads watched plugin changes.'
