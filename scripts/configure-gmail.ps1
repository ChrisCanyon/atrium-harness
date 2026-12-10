param(
    [string]$OAuthClientPath,
    [string]$LabPath,
    [ValidateRange(1024,65535)][int]$CallbackPort = 19876,
    [switch]$PrepareOnly,
    [switch]$AllowMarkRead
)
$ErrorActionPreference = 'Stop'
if (-not $LabPath) { $LabPath = if ($env:ATRIUM_OPENCHAMBER_HOME) { $env:ATRIUM_OPENCHAMBER_HOME } else { Join-Path $env:LOCALAPPDATA 'Atrium/OpenChamber' } }
$path = Join-Path $LabPath '.config/opencode/opencode.jsonc'
# Work only on application-local native config; never store OAuth secrets in source.
$config = if (Test-Path -LiteralPath $path) {
    try { Get-Content -LiteralPath $path -Raw | ConvertFrom-Json }
    catch { throw 'The local OpenCode config must be valid JSON for this helper. Existing file was not changed; merge the Gmail entry manually if it uses JSONC comments.' }
} else { [pscustomobject]@{} }
$server = [pscustomobject]@{
    type = 'remote'
    url = 'https://gmailmcp.googleapis.com/mcp/v1'
    codemode = $false
    disabled = [bool]$PrepareOnly
}
if (-not $PrepareOnly) {
    if (-not $OAuthClientPath) { throw 'Supply the downloaded Google OAuth client JSON with -OAuthClientPath, or use -PrepareOnly.' }
    $download = Get-Content -LiteralPath $OAuthClientPath -Raw | ConvertFrom-Json
    $client = if ($download.web) { $download.web } else { $download.installed }
    if (-not $client.client_id -or -not $client.client_secret) { throw 'Google client JSON is missing its client ID or secret.' }
    $redirect = "http://127.0.0.1:$CallbackPort/callback"
    if ($download.web -and $redirect -notin @($client.redirect_uris)) {
        throw "Register $redirect on the Google Web application OAuth client, then download its updated JSON. No configuration changed."
    }
    $server | Add-Member -NotePropertyName oauth -NotePropertyValue ([pscustomobject]@{
        client_id = $client.client_id
        client_secret = $client.client_secret
        callback_port = $CallbackPort
        redirect_uri = $redirect
        scope = $(if ($AllowMarkRead) { 'https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/gmail.compose offline_access' } else { 'https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.compose offline_access' })
    })
}
if (-not $config.mcp) { $config | Add-Member -NotePropertyName mcp -NotePropertyValue ([pscustomobject]@{}) }
if (-not $config.mcp.servers) { $config.mcp | Add-Member -NotePropertyName servers -NotePropertyValue ([pscustomobject]@{}) }
if ($PrepareOnly -and $config.mcp.servers.gmail) { throw 'Gmail is already configured; preparation will not overwrite an existing connection.' }
$config.mcp.servers | Add-Member -NotePropertyName gmail -NotePropertyValue $server -Force
$denyRules = @(
    @{action='gmail_*';resource='*';effect='deny'},
    @{action='opencode_list_mcp_resources';resource='gmail';effect='deny'},
    @{action='opencode_read_mcp_resource';resource='gmail:*';effect='deny'}
)
$rules = @($config.permissions | Where-Object { $null -ne $_ })
foreach ($rule in $denyRules) {
    if (-not ($rules | Where-Object {$_.action -eq $rule.action -and $_.resource -eq $rule.resource -and $_.effect -eq 'deny'})) { $rules += [pscustomobject]$rule }
}
$config | Add-Member NoteProperty permissions $rules -Force
New-Item -ItemType Directory -Force (Split-Path $path -Parent) | Out-Null
$temp = "$path.tmp"
[IO.File]::WriteAllText($temp, ($config | ConvertTo-Json -Depth 100), [Text.UTF8Encoding]::new($false))
Move-Item -LiteralPath $temp -Destination $path -Force
if ($PrepareOnly) { Write-Output 'Gmail registered but disconnected pending Google OAuth setup.' }
else { Write-Output 'Gmail configured locally. Refresh OpenCode while idle, then sign in under MCP servers. No credentials were printed.' }
