<#
.SYNOPSIS
  The gate for every core change: runs the core's tests and every app's tests against this core,
  and fails when the real data folder or device.json changed during the run. It also fails, never skips,
  when node, a repo's node_modules or a bundle build is missing, and when a built browser bundle (the core's
  isaya-blocks.js, iSaya-md's vendored editor bundle) differs from what its sources build.

.PARAMETER Apps
  App folders. Default: <repo>\Apps\iSaya-Terminal, iSaya-md and iSaya-db, where repo is the iSaya
  repo two levels above this core. With powershell -File, pass several as one comma-separated value.

.PARAMETER RealRoot
  The folder that holds the real Data folder, for a device whose device.json names no data folder
  yet (setup not run). Used only then. No default.

.PARAMETER DataProbe
  Self-test of the real-data check: watch this folder (it must lie under %TEMP%) instead of the
  real paths, and write one throwaway file into it after the tests. The run must then fail with
  that file named. Never point it at real data.

.EXAMPLE
  powershell -File tools\check-apps.ps1
  powershell -File tools\check-apps.ps1 -Apps "C:\path\iSaya-Terminal,C:\path\iSaya-md,C:\path\iSaya-db"
#>
param(
    [string[]]$Apps,
    [string]$DataProbe,
    [string]$RealRoot
)

$ErrorActionPreference = 'Continue'
$Core = Split-Path -Parent $PSScriptRoot
$Root = Split-Path -Parent (Split-Path -Parent $Core)
$DataCheck = Join-Path $PSScriptRoot 'datacheck.py'
$Summary = New-Object System.Collections.Generic.List[string]
$Failed = $false

function Add-Line([string]$text, [bool]$ok) {
    if (-not $ok) { $script:Failed = $true }
    $script:Summary.Add($text)
}

# --- apps --------------------------------------------------------------------------------
if (-not $Apps -or $Apps.Count -eq 0) {
    $Apps = @('iSaya-Terminal', 'iSaya-md', 'iSaya-db') | ForEach-Object { Join-Path (Join-Path $Root 'Apps') $_ }
}
$Apps = @($Apps | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

# --- test runner: python -m pytest, else uv with a throwaway pytest ----------------------
$null = & python -m pytest --version 2>$null
if ($LASTEXITCODE -eq 0) {
    $Runner = @('python', '-m', 'pytest')
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
    $Runner = @('uv', 'run', '--no-project', '--python', '3.11', '--with', 'pytest', 'python', '-m', 'pytest')
} else {
    Write-Host 'check-apps: pytest not found (python -m pytest fails and uv is missing)'
    exit 2
}
Write-Host ("check-apps: runner = " + ($Runner -join ' '))

# --- what to watch -----------------------------------------------------------------------
$Watch = New-Object System.Collections.Generic.List[string]
if ($DataProbe) {
    $probe = [System.IO.Path]::GetFullPath($DataProbe)
    $temp = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
    if (-not $probe.StartsWith($temp, [System.StringComparison]::OrdinalIgnoreCase)) {
        Write-Host "check-apps: -DataProbe must lie under $temp (refused: $probe)"
        exit 2
    }
    $Watch.Add($probe)
    Write-Host "check-apps: DataProbe mode, watching only $probe"
} else {
    $json = & python $DataCheck paths @(if ($RealRoot) { $RealRoot })
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'check-apps: could not work out the real paths (tools\datacheck.py paths failed)'
        exit 2
    }
    $real = ($json -join "`n") | ConvertFrom-Json
    Write-Host ("check-apps: real paths: device.json = " + $real.device_json + "; data = " + $real.data)
    $Watch.Add($real.device_json)
    if ($real.data) {
        $Watch.Add($real.data)
    } else {
        Write-Host ("check-apps: real data folder not known, so it cannot be watched (run setup, or pass -RealRoot):" + $real.data_reason)
        exit 2
    }
    # Overrides the caller already had point at the caller's own data: watch those too.
    if ($env:ISAYA_DATA) { $Watch.Add($env:ISAYA_DATA) }
    if ($env:ISAYA_CORE_HOME) { $Watch.Add((Join-Path $env:ISAYA_CORE_HOME 'device.json')) }
}
$Watch | ForEach-Object { Write-Host "check-apps: watching $_" }

# --- temp folders and environment for the child runs -------------------------------------
$Work = Join-Path ([System.IO.Path]::GetTempPath()) ('isaya-check-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Force -Path $Work
$Before = Join-Path $Work 'before.json'
$After = Join-Path $Work 'after.json'
$Saved = @{}
foreach ($name in @('ISAYA_DATA', 'ISAYA_CORE_HOME', 'ISAYA_CORE', 'ISAYA_NEED_NODE')) {
    $Saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

try {
    & python $DataCheck snapshot $Before @Watch
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'check-apps: snapshot before the run failed'
        exit 2
    }

    $env:ISAYA_DATA = Join-Path $Work 'data'
    $env:ISAYA_CORE_HOME = Join-Path $Work 'core-home'
    $env:ISAYA_CORE = $Core
    $env:ISAYA_NEED_NODE = '1'  # tests that need node fail instead of skipping

    # --- browser bundles: node is there, and every built bundle is exactly what its sources build ------------
    # The core's isaya-blocks.js (npm run build) and an app's vendored bundle (npm run build:vendor, iSaya-md: it takes
    # Lezer from the core's bundle). Each is rebuilt into a temp file with the same esbuild arguments and compared.
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        Add-Line 'bundles: FAIL (node is not installed)' $false
    } else {
        foreach ($t in @(@{ Name = 'core'; Path = $Core }) + @($Apps | ForEach-Object { @{ Name = (Split-Path -Leaf $_); Path = $_ } })) {
            $pkgFile = Join-Path $t.Path 'package.json'
            if (-not (Test-Path -LiteralPath $pkgFile)) { continue }
            $pkg = Get-Content -LiteralPath $pkgFile -Raw | ConvertFrom-Json
            foreach ($scriptName in @('build', 'build:vendor')) {
                $line = $pkg.scripts.$scriptName
                if (-not $line) { continue }
                $esbuild = Join-Path $t.Path 'node_modules\.bin\esbuild.cmd'
                if (-not (Test-Path -LiteralPath $esbuild)) {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": FAIL (node_modules missing: run npm ci in " + $t.Path + ")") $false
                    continue
                }
                $parts = @($line -split ' ' | Where-Object { $_ })
                $outArg = $parts | Where-Object { $_ -like '--outfile=*' } | Select-Object -First 1
                if (-not $outArg) {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": FAIL (no --outfile in the script)") $false
                    continue
                }
                $target = Join-Path $t.Path ($outArg.Substring(10))
                $fresh = Join-Path $Work ($t.Name + '-' + ($scriptName -replace ':', '-') + '.js')
                $buildArgs = @($parts[1..($parts.Count - 1)] | ForEach-Object { if ($_ -like '--outfile=*') { '--outfile=' + $fresh } else { $_ } })
                Push-Location -LiteralPath $t.Path
                try { & $esbuild @buildArgs 2>&1 | Out-Null; $code = $LASTEXITCODE } finally { Pop-Location }
                if ($code -ne 0 -or -not (Test-Path -LiteralPath $fresh)) {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": FAIL (the build failed)") $false
                } elseif (-not (Test-Path -LiteralPath $target)) {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": FAIL (missing " + $target + ")") $false
                } elseif ((Get-FileHash -LiteralPath $fresh).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": FAIL (" + $target + " is not what its sources build: npm run " + $scriptName + ")") $false
                } else {
                    Add-Line ("bundle " + $t.Name + " " + $scriptName + ": rebuilt, identical") $true
                }
            }
        }
    }

    $targets = @(@{ Name = 'core'; Path = $Core }) + @($Apps | ForEach-Object { @{ Name = (Split-Path -Leaf $_); Path = $_ } })
    foreach ($t in $targets) {
        if (-not (Test-Path -LiteralPath $t.Path -PathType Container)) {
            Add-Line ("tests " + $t.Name + ": FAIL (folder not found: " + $t.Path + ")") $false
            continue
        }
        Write-Host ""
        Write-Host ("=== tests " + $t.Name + " (" + $t.Path + ")")
        Push-Location -LiteralPath $t.Path
        try {
            $rest = @()
            if ($Runner.Count -gt 1) { $rest = $Runner[1..($Runner.Count - 1)] }
            & $Runner[0] @rest -q
            $code = $LASTEXITCODE
        } finally {
            Pop-Location
        }
        if ($code -eq 0) {
            Add-Line ("tests " + $t.Name + ": PASS") $true
        } else {
            Add-Line ("tests " + $t.Name + ": FAIL (pytest exit " + $code + ")") $false
        }
    }

    # --- guard: with the env the test runs had, every app must load THIS core, not another isaya-core -----
    $probe = Join-Path $PSScriptRoot 'coreprobe.py'
    $here = [System.IO.Path]::GetFullPath($Core).TrimEnd([char]92).ToLowerInvariant()
    foreach ($app in $Apps) {
        $leaf = Split-Path -Leaf $app
        $got = (& python $probe $app 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            Add-Line ("core guard " + $leaf + ": FAIL (" + $got + ")") $false
        } elseif ($got.TrimEnd([char]92).ToLowerInvariant() -ne $here) {
            Add-Line ("core guard " + $leaf + ": FAIL (loaded " + $got + ", expected " + $Core + ")") $false
        } else {
            Add-Line ("core guard " + $leaf + ": loads this core") $true
        }
    }


    foreach ($name in $Saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $Saved[$name], 'Process')
    }

    if ($DataProbe) {
        $null = New-Item -ItemType Directory -Force -Path $Watch[0]
        Set-Content -LiteralPath (Join-Path $Watch[0] 'probe-change.txt') -Value 'deliberate throwaway change' -Encoding UTF8
        Write-Host 'check-apps: DataProbe wrote probe-change.txt (the data check must now fail)'
    }

    & python $DataCheck snapshot $After @Watch
    if ($LASTEXITCODE -ne 0) {
        Add-Line 'real data: FAIL (snapshot after the run failed)' $false
    } else {
        $changed = @(& python $DataCheck compare $Before $After)
        if ($LASTEXITCODE -eq 0) {
            Add-Line ("real data: unchanged (" + $Watch.Count + " paths watched)") $true
        } else {
            Add-Line ("real data: FAIL, changed during the run: " + ($changed -join '; ')) $false
        }
    }

    # --- bootstrap: each app's copy must be byte-identical to tools\boot.py ---------------
    $boot = Join-Path $PSScriptRoot 'boot.py'
    if (-not (Test-Path -LiteralPath $boot)) {
        Add-Line 'boot check skipped: tools\boot.py not built yet' $true
    } else {
        $want = (Get-FileHash -LiteralPath $boot -Algorithm SHA256).Hash
        foreach ($app in $Apps) {
            $leaf = Split-Path -Leaf $app
            if (Test-Path -LiteralPath (Join-Path $app 'isaya_md') -PathType Container) {
                $copy = Join-Path $app 'isaya_md\core_boot.py'
            } elseif (Test-Path -LiteralPath (Join-Path $app 'isaya_db') -PathType Container) {
                $copy = Join-Path $app 'isaya_db\core_boot.py'
            } else {
                $copy = Join-Path $app 'core_boot.py'
            }
            if (-not (Test-Path -LiteralPath $copy)) {
                Add-Line ("boot " + $leaf + ": FAIL (missing " + $copy + ")") $false
            } elseif ((Get-FileHash -LiteralPath $copy -Algorithm SHA256).Hash -ne $want) {
                Add-Line ("boot " + $leaf + ": FAIL (differs from tools\boot.py)") $false
            } else {
                Add-Line ("boot " + $leaf + ": identical") $true
            }
        }
    }
} finally {
    foreach ($name in $Saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $Saved[$name], 'Process')
    }
    Remove-Item -LiteralPath $Work -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "=== check-apps summary"
$Summary | ForEach-Object { Write-Host $_ }
if ($Failed) {
    Write-Host 'check-apps: FAILED'
    exit 1
}
Write-Host 'check-apps: all green'
exit 0
