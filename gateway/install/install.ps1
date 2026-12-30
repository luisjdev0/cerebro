# Installs the `cerebro` CLI binary for Windows (amd64) from GitHub Releases.
#
# Served by this deployment's gateway at /install/install.ps1 (static file, see
# gateway/Caddyfile) -- meant to be run as:
#
#   irm https://<your-gateway>/install/install.ps1 | iex
#
# Only downloads and installs the binary -- it does NOT know this deployment's
# public URL or any credentials. After installing, run `cerebro login` yourself
# (interactive; or `cerebro login --user <name> --url <gateway URL>`, or with
# `--token <token>`) (see
# luisjdev-pendientes/ecosistema-cerebro for why: a static script has no
# reliable way to know the URL it was fetched through, and `cerebro login`
# already does exactly this, tested and working).

$ErrorActionPreference = "Stop"

$CerebroRepo = if ($env:CEREBRO_REPO) { $env:CEREBRO_REPO } else { "luisjdev0/cerebro" }
$InstallDir = if ($env:CEREBRO_INSTALL_DIR) { $env:CEREBRO_INSTALL_DIR } else { "$env:USERPROFILE\.cerebro\bin" }
$AssetName = "cerebro-windows-amd64.exe"
$Release = "https://github.com/$CerebroRepo/releases/latest/download"
$DestFile = Join-Path $InstallDir "cerebro.exe"

# Downloaded aside: nothing is installed unless it matches the release's SHA256SUMS.
$Tmp = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    $Downloaded = Join-Path $Tmp $AssetName
    Write-Host "Downloading $Release/$AssetName..."
    Invoke-WebRequest -UseBasicParsing -Uri "$Release/$AssetName" -OutFile $Downloaded

    if ($env:CEREBRO_SKIP_CHECKSUM -ne "1") {
        $Sums = Join-Path $Tmp "SHA256SUMS"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "$Release/SHA256SUMS" -OutFile $Sums
        } catch {
            throw "This release publishes no SHA256SUMS, so the binary cannot be checked. Releases before 4.0 have none: set CEREBRO_SKIP_CHECKSUM=1 to install one anyway."
        }
        $Line = Get-Content $Sums | Where-Object { ($_ -split "\s+")[1] -in @($AssetName, "*$AssetName") } | Select-Object -First 1
        if (-not $Line -or ($Line -split "\s+")[0] -ne (Get-FileHash -Algorithm SHA256 $Downloaded).Hash) {
            throw "Checksum mismatch for ${AssetName}: nothing was installed."
        }
        Write-Host "Checksum verified."
    }

    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    Move-Item -Force -Path $Downloaded -Destination $DestFile
} finally {
    Remove-Item -Recurse -Force -Path $Tmp
}

Write-Host "cerebro installed to $DestFile"

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$InstallDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$InstallDir", "User")
    Write-Host ""
    Write-Host "Added $InstallDir to your user PATH. Open a new terminal for it to take effect."
}

Write-Host ""
Write-Host "Next step: run 'cerebro login' (username and password, or a token) and enter your gateway URL."
