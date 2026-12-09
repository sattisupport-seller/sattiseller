# Satti QA watchdog controller. One "tick" per run; Task Scheduler runs it at logon and every 10 minutes.
# It never runs tests itself. It only: checks load/temperature, checks whether a Claude Code CLI process is
# alive and making progress (heartbeat in STATE.json), and if no CLI is running and the audit is not DONE,
# starts ONE headless worker (claude -p) that resumes from QA_AUDIT/STATE.json.
# ASCII only (Windows PowerShell 5.1 reads BOM-less files as ANSI).
param(
    [string]$Repo = "C:\Users\user\Desktop\satti-seller",
    [string]$StateDir = "",                 # default: $Repo\QA_AUDIT
    [ValidateSet("claude", "test")][string]$WorkerKind = "claude",
    [int]$HangMinutes = 60,                 # heartbeat older than this = suspicious
    [int]$IdleTicksToKill = 2,              # consecutive suspicious+idle ticks before stopping a stuck CLI
    [int]$LimitCooldownMinutes = 10,
    [double]$TempPauseC = 90,
    [double]$TempKillC = 95,
    [int]$MinFreeRamMB = 350,
    [int]$TestPhaseSeconds = 25             # test mode only
)
$ErrorActionPreference = "Continue"
if (-not $StateDir) { $StateDir = Join-Path $Repo "QA_AUDIT" }
New-Item -ItemType Directory -Force $StateDir | Out-Null
$LogFile = Join-Path $StateDir "watchdog.log"
$StateFile = Join-Path $StateDir "STATE.json"
$WdFile = Join-Path $StateDir "watchdog_state.json"
$PauseFile = Join-Path $StateDir "PAUSE"
$LockFile = Join-Path $StateDir ".watchdog.lock"
$WorkerLogs = Join-Path $StateDir "worker-logs"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$ClaudeExe = "C:\Users\user\.local\bin\claude.exe"

function Write-Log([string]$msg) {
    $line = "{0:yyyy-MM-dd HH:mm:ss} [{1}] {2}" -f (Get-Date), $WorkerKind, $msg
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
    Write-Host $line
}
function Read-Json([string]$path) {
    if (-not (Test-Path $path)) { return $null }
    try { return (Get-Content $path -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { return $null }
}
function Save-Wd($wd) { $wd | ConvertTo-Json -Depth 6 | Set-Content -Path $WdFile -Encoding UTF8 }

# ---- single tick at a time ----
if (Test-Path $LockFile) {
    $age = ((Get-Date) - (Get-Item $LockFile).LastWriteTime).TotalMinutes
    if ($age -lt 9) { Write-Log "another tick is running (lock age $([int]$age) min) - skip"; exit 0 }
    Write-Log "stale lock ($([int]$age) min) - taking over"
}
Set-Content -Path $LockFile -Value $PID
try {
    $wd = Read-Json $WdFile
    if (-not $wd) { $wd = [pscustomobject]@{} }
    foreach ($k in "worker_pid", "worker_started", "worker_log", "launches", "limit_until", "fail_streak", "idle_ticks", "last_cpu_pid", "last_cpu_sec", "thermal_pause") {
        if (-not ($wd.PSObject.Properties.Name -contains $k)) { $wd | Add-Member -NotePropertyName $k -NotePropertyValue $null }
    }
    if (-not $wd.launches) { $wd.launches = 0 }
    if (-not $wd.fail_streak) { $wd.fail_streak = 0 }
    if (-not $wd.idle_ticks) { $wd.idle_ticks = 0 }

    # ---- load and temperature ----
    $os = Get-CimInstance Win32_OperatingSystem
    $freeMB = [int]($os.FreePhysicalMemory / 1024)
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    $temp = $null
    try {
        # locale-independent (Get-Counter names are localized on Russian Windows)
        $z = Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation -ErrorAction Stop
        $k = ($z | Measure-Object -Property HighPrecisionTemperature -Maximum).Maximum / 10.0
        if ($k -gt 200) { $temp = [math]::Round($k - 273.15, 1) }
    } catch { }
    $tempTxt = if ($null -ne $temp) { "$temp C (ACPI thermal zone)" } else { "n/a" }
    Write-Log "load: cpu=$cpu% freeRAM=${freeMB}MB temp=$tempTxt"

    $heavy = Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and $_.CommandLine -match 'satti-seller' -and $_.CommandLine -match 'pytest|jest|release_check'
    }
    if ($null -ne $temp -and $temp -ge $TempKillC) {
        foreach ($p in $heavy) { Write-Log "OVERHEAT $temp C: stopping heavy test process $($p.ProcessId) $($p.Name)"; Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    if (($null -ne $temp -and $temp -ge $TempPauseC) -or $freeMB -lt $MinFreeRamMB) {
        $reason = "temp=$tempTxt freeRAM=${freeMB}MB at $(Get-Date -Format s)"
        Set-Content -Path $PauseFile -Value "PAUSE heavy work: $reason" -Encoding UTF8
        $wd.thermal_pause = $true
        Write-Log "PAUSE flag set: $reason (workers must not start heavy tests while QA_AUDIT\PAUSE exists)"
    } elseif ($wd.thermal_pause -and (Test-Path $PauseFile) -and (($null -eq $temp) -or $temp -lt ($TempPauseC - 10))) {
        Remove-Item $PauseFile -Force; $wd.thermal_pause = $false
        Write-Log "PAUSE flag cleared (cooled down / memory ok)"
    }

    # ---- audit state ----
    $state = Read-Json $StateFile
    if (-not $state) { Write-Log "STATE.json missing or unreadable - nothing to resume"; Save-Wd $wd; exit 0 }
    if ($state.status -eq "DONE") { Write-Log "STATE.status=DONE - audit finished, nothing to do"; Save-Wd $wd; exit 0 }
    $hb = $null
    try { $hb = [datetime]::Parse($state.heartbeat) } catch { $hb = (Get-Item $StateFile).LastWriteTime }
    $hbAge = [int]((Get-Date) - $hb).TotalMinutes

    # ---- find running worker processes ----
    if ($WorkerKind -eq "claude") {
        $procs = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "claude.exe" -and $_.ExecutablePath -and $_.ExecutablePath -like "*\.local\bin\claude.exe" })
    } else {
        $procs = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -match 'test-worker\.ps1' -and $_.CommandLine -match [regex]::Escape($StateDir) })
    }

    if ($procs.Count -gt 0) {
        $p = $procs[0]
        $cpuSec = 0
        try { $cpuSec = [int](Get-Process -Id $p.ProcessId -ErrorAction Stop).TotalProcessorTime.TotalSeconds } catch { }
        $delta = if ($wd.last_cpu_pid -eq $p.ProcessId -and $null -ne $wd.last_cpu_sec) { $cpuSec - [int]$wd.last_cpu_sec } else { 999 }
        $wd.last_cpu_pid = $p.ProcessId; $wd.last_cpu_sec = $cpuSec
        $busyKids = @($heavy).Count
        if ($procs.Count -gt 1) { Write-Log "WARNING: $($procs.Count) CLI processes running ($((($procs | ForEach-Object ProcessId) -join ','))) - not starting anything" }
        if ($hbAge -lt $HangMinutes) {
            $wd.idle_ticks = 0
            Write-Log "alive: pid=$($p.ProcessId) heartbeat ${hbAge} min ago, step='$($state.next_step)' - no action"
        } elseif ($delta -lt 3 -and $busyKids -eq 0) {
            $wd.idle_ticks = [int]$wd.idle_ticks + 1
            Write-Log "SUSPECT HANG: pid=$($p.ProcessId) heartbeat ${hbAge} min old, cpu delta ${delta}s, no test processes (idle tick $($wd.idle_ticks)/$IdleTicksToKill)"
            if ($wd.idle_ticks -ge $IdleTicksToKill -and $procs.Count -eq 1) {
                Write-Log "RECOVERY: stopping stuck process $($p.ProcessId); a worker will resume from STATE.json"
                Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
                Start-Sleep -Seconds 3
                $wd.idle_ticks = 0
                $procs = @()
            }
        } else {
            $wd.idle_ticks = 0
            Write-Log "busy: pid=$($p.ProcessId) heartbeat ${hbAge} min old but cpu delta ${delta}s / test processes $busyKids - waiting"
        }
    }

    if ($procs.Count -eq 0) {
        # previous worker finished? inspect its output for usage limits / failures
        if ($wd.worker_pid -and $wd.worker_log -and (Test-Path $wd.worker_log)) {
            $tail = (Get-Content $wd.worker_log -Tail 60 -ErrorAction SilentlyContinue) -join "`n"
            $errTail = ""
            if (Test-Path ($wd.worker_log + ".err")) { $errTail = (Get-Content ($wd.worker_log + ".err") -Tail 30 -ErrorAction SilentlyContinue) -join "`n" }
            $all = $tail + "`n" + $errTail
            if ($all -match '(?i)usage limit|limit reached|rate.?limit|hit your limit|out of extra usage|429|overloaded') {
                $wd.limit_until = (Get-Date).AddMinutes($LimitCooldownMinutes).ToString("s")
                Write-Log "LIMIT: worker $($wd.worker_pid) ended on a usage/rate limit - next attempt not before $($wd.limit_until)"
            } elseif ($all -match '(?i)"is_error"\s*:\s*true|not logged in|authentication|invalid api key') {
                $wd.fail_streak = [int]$wd.fail_streak + 1
                Write-Log "worker $($wd.worker_pid) ended with an error (fail streak $($wd.fail_streak)); log $($wd.worker_log)"
            } else {
                $wd.fail_streak = 0
                Write-Log "worker $($wd.worker_pid) is gone (finished its run or crashed, no limit/auth error in its output); log $($wd.worker_log)"
            }
            $wd.worker_pid = $null
        }
        $now = Get-Date
        $blockedUntil = $null
        if ($wd.limit_until) { $blockedUntil = [datetime]::Parse($wd.limit_until) }
        if ([int]$wd.fail_streak -gt 0) {
            $back = [math]::Min(10 * [math]::Pow(2, [int]$wd.fail_streak - 1), 60)
            $fb = $now.AddMinutes(-1)
            if ($wd.worker_started) { $fb = ([datetime]::Parse($wd.worker_started)).AddMinutes($back) }
            if (-not $blockedUntil -or $fb -gt $blockedUntil) { $blockedUntil = $fb }
        }
        if ($blockedUntil -and $now -lt $blockedUntil) {
            Write-Log "no CLI running; waiting (limit/backoff) until $($blockedUntil.ToString('s'))"
        } elseif (Test-Path $PauseFile) {
            Write-Log "no CLI running, but PAUSE flag present: $((Get-Content $PauseFile -Raw).Trim()) - not starting"
        } else {
            # last re-check right before launch: never two instances
            $again = if ($WorkerKind -eq "claude") { @(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "claude.exe" -and $_.ExecutablePath -like "*\.local\bin\claude.exe" }) } else { @() }
            if ($again.Count -gt 0) { Write-Log "CLI appeared meanwhile - not starting"; Save-Wd $wd; exit 0 }
            New-Item -ItemType Directory -Force $WorkerLogs | Out-Null
            $out = Join-Path $WorkerLogs ("worker-{0:yyyyMMdd-HHmmss}.json" -f $now)
            if ($WorkerKind -eq "claude") {
                $prompt = "Autonomous QA audit worker. Read C:\Users\user\satti-qa-watchdog\worker-prompt.md and follow it exactly. Resume from QA_AUDIT\STATE.json; do not redo completed phases."
                $wargs = @("-p", "`"$prompt`"", "--permission-mode", "auto", "--permission-prompts", "none", "--output-format", "json", "--name", "satti-qa-worker")
                $proc = Start-Process -FilePath $ClaudeExe -ArgumentList $wargs -WorkingDirectory $Repo -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError ($out + ".err") -PassThru
            } else {
                $wargs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$Here\test-worker.ps1`"", "-StateDir", "`"$StateDir`"", "-SecondsPerPhase", $TestPhaseSeconds)
                $proc = Start-Process -FilePath "powershell.exe" -ArgumentList $wargs -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError ($out + ".err") -PassThru
            }
            $wd.worker_pid = $proc.Id; $wd.worker_started = $now.ToString("s"); $wd.worker_log = $out
            $wd.launches = [int]$wd.launches + 1
            Write-Log "RESUME: no CLI running and status=$($state.status); started worker pid=$($proc.Id) (launch #$($wd.launches)) from step '$($state.next_step)'; output $out"
        }
    }
    Save-Wd $wd
} finally {
    Remove-Item $LockFile -Force -ErrorAction SilentlyContinue
}
