# Installs agentjig into the user-level Codex folders: skills from every pack, all agents, and
# optionally the agentjig guard hook (-Guard).
# Local file copy only: no network, no elevation, no registry.
# Existing same-name skills move to <parent>\.agentjig-backups\<timestamp>\; other files are renamed
# <name>.bak-<timestamp>. Nothing is deleted.
# Preview without changing or executing anything:   .\tools\install.ps1 -WhatIf -Guard
[CmdletBinding(SupportsShouldProcess)]
param(
  [string]$SkillsDest = (Join-Path $HOME ".agents\skills"),
  [string]$CodexHome  = $(if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }),
  [string[]]$Packs    = @("agentjig"),
  [switch]$Guard,
  [switch]$ReplaceHooks,          # replace an existing hooks.json (after backing it up)
  [string]$Python,                # python command for the hook: "py -3" (default if available) or a path WITHOUT spaces
  [switch]$NoProbe                # skip the read-only hardware / local-model fit report
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$AgentsDest = Join-Path $CodexHome "agents"
$utf8 = New-Object System.Text.UTF8Encoding $false   # no BOM: JSON parsers dislike it

function Backup-IfPresent([string]$Path) {
  if (Test-Path -LiteralPath $Path) {
    $bak = "$Path.bak-$stamp"
    if ($PSCmdlet.ShouldProcess($Path, "Rename existing to $bak")) {
      Move-Item -LiteralPath $Path -Destination $bak
      Write-Host "backup -> $bak"
    }
  }
}
function Backup-Skill([string]$Path) {
  # Skills are backed up OUTSIDE the skills folder so agents never load duplicate skills.
  if (Test-Path -LiteralPath $Path) {
    $bakDir = Join-Path (Split-Path -Parent $SkillsDest) ".agentjig-backups\$stamp\skills"
    if ($PSCmdlet.ShouldProcess($Path, "Move existing to $bakDir")) {
      New-Item -ItemType Directory -Force -Path $bakDir | Out-Null
      Move-Item -LiteralPath $Path -Destination (Join-Path $bakDir (Split-Path -Leaf $Path))
      Write-Host "backup -> $bakDir"
    }
  }
}
function Ensure-Dir([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path) -and $PSCmdlet.ShouldProcess($Path, "Create directory")) {
    New-Item -ItemType Directory -Path $Path | Out-Null
  }
}

Ensure-Dir $SkillsDest
Ensure-Dir $AgentsDest

foreach ($pack in $Packs) {
  $skills = Join-Path $root "plugins\$pack\skills"
  if (-not (Test-Path -LiteralPath $skills)) { throw "Unknown pack '$pack' (no $skills)" }
  Get-ChildItem -LiteralPath $skills -Directory | ForEach-Object {
    $target = Join-Path $SkillsDest $_.Name
    Backup-Skill $target
    if ($PSCmdlet.ShouldProcess($target, "Copy skill ($pack)")) {
      Copy-Item -LiteralPath $_.FullName -Destination $target -Recurse
      Write-Host "skill  -> $target"
    }
  }
}

Get-ChildItem -LiteralPath (Join-Path $root "agents") -Filter *.toml -Recurse | ForEach-Object {
  $target = Join-Path $AgentsDest $_.Name
  Backup-IfPresent $target
  if ($PSCmdlet.ShouldProcess($target, "Copy agent")) {
    Copy-Item -LiteralPath $_.FullName -Destination $target
    Write-Host "agent  -> $target"
  }
}

if ($Guard) {
  if (-not $Python) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py -3" }
    elseif ($cmd = Get-Command python -ErrorAction SilentlyContinue) { $Python = $cmd.Source }
    else { throw "Python not found. Install Python 3.11+ (with the py launcher), or pass -Python C:\path\python.exe" }
  }
  if ($Python -match "WindowsApps") {
    throw "'$Python' is the Microsoft Store alias, not a real Python. Install Python 3.11+ and use the 'py' launcher."
  }
  if ($Python -ne "py -3" -and $Python -match "\s") {
    # The hook command must parse the same in PowerShell, cmd and sh: an unquoted executable + quoted script.
    throw "Python path '$Python' contains spaces. Use -Python 'py -3' (recommended) or a path without spaces."
  }
  if (-not $WhatIfPreference) {
    $pyArgs = $Python -split " "
    $ok = & $pyArgs[0] @($pyArgs[1..($pyArgs.Length)] | Where-Object { $_ }) -c "import sys; print(sys.version_info >= (3, 11))"
    if ($ok -ne "True") { throw "'$Python' is older than Python 3.11." }
  }

  $hooksDir = Join-Path $CodexHome "hooks"
  Ensure-Dir $hooksDir
  $guardPath = Join-Path $hooksDir "agentjig_guard.py"
  Backup-IfPresent $guardPath
  if ($PSCmdlet.ShouldProcess($guardPath, "Copy guard")) {
    Copy-Item -LiteralPath (Join-Path $root "plugins\agentjig-guard\scripts\agentjig_guard.py") -Destination $guardPath
    Write-Host "guard  -> $guardPath"
  }
  # same order the guard uses: $AGENTJIG_HOME\guard.allow.json wins over the legacy file next to the guard
  $home2 = if ($env:AGENTJIG_HOME) { $env:AGENTJIG_HOME } else { Join-Path $HOME ".agentjig" }
  $shared = Join-Path $home2 "guard.allow.json"
  $allow = Join-Path $hooksDir "agentjig_guard.allow.json"
  if (Test-Path -LiteralPath $shared) {
    Write-Host "allow  -> $shared  (already in force; edit this one)"
  } elseif (-not (Test-Path -LiteralPath $allow) -and $PSCmdlet.ShouldProcess($allow, "Create allowlist from example")) {
    Copy-Item -LiteralPath (Join-Path $root "plugins\agentjig-guard\agentjig_guard.allow.example.json") -Destination $allow
    Write-Host "allow  -> $allow  (EDIT IT: your org, package mirror, approved packages)"
  } else {
    Write-Host "allow  -> $allow  (in force)"
  }

  $tpl = Get-Content -Raw -LiteralPath (Join-Path $root "plugins\agentjig-guard\codex-hooks.template.json") | ConvertFrom-Json
  foreach ($evt in $tpl.hooks.PSObject.Properties) {
    foreach ($group in $evt.Value) {
      foreach ($h in $group.hooks) {
        $h.command = $h.command.Replace("__PYTHON__", $Python).Replace("__GUARD__", $guardPath)
        $h.commandWindows = $h.commandWindows.Replace("__PYTHON__", $Python).Replace("__GUARD__", $guardPath)
      }
    }
  }
  $json = $tpl | ConvertTo-Json -Depth 10
  $hooksFile = Join-Path $CodexHome "hooks.json"
  if ((Test-Path -LiteralPath $hooksFile) -and -not $ReplaceHooks) {
    $hooksFile = Join-Path $CodexHome "hooks.agentjig.json"
    Write-Warning "An existing hooks.json was left untouched. Merge the entries from $hooksFile into it by hand, or re-run with -ReplaceHooks (it backs up the old file)."
  }
  Backup-IfPresent $hooksFile
  if ($PSCmdlet.ShouldProcess($hooksFile, "Write hook config")) {
    [System.IO.File]::WriteAllText($hooksFile, $json, $utf8)
    Write-Host "hooks  -> $hooksFile"
  }
  Write-Host "`nGuard installed. Next:"
  Write-Host "  1. In Codex, open /hooks (CLI) or Settings > Hooks (app) and REVIEW + TRUST the agentjig guard hooks."
  Write-Host "  2. Prove it runs: ask Codex to run 'curl -k https://example.com'. It must be BLOCKED, and a new line"
  Write-Host "     must appear in $(Join-Path $(if ($env:AGENTJIG_HOME) { $env:AGENTJIG_HOME } else { Join-Path $HOME '.agentjig' }) 'audit'). If not, the guard is NOT active; see docs/getting-started/github-org-setup.md."
}

if (-not $NoProbe -and -not $WhatIfPreference) {
  $py = if (Get-Command py -ErrorAction SilentlyContinue) { @("py", "-3") } elseif (Get-Command python -ErrorAction SilentlyContinue) { @("python") } else { $null }
  if ($py) {
    Write-Host "`n--- Local model fit for this machine (read-only; nothing is downloaded) ---"
    & $py[0] @($py | Select-Object -Skip 1) (Join-Path $root "plugins\agentjig\skills\local-models\scripts\hw_probe.py")
  }
}

Write-Host "`nDone. Start a NEW Codex session, then type `$ to see the skills."
Write-Host "Not copied (read them in the repo): docs\, templates\."
