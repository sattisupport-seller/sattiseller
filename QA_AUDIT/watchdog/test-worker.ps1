# Dummy worker for the recovery demo. Behaves like the real worker: reads STATE.json, resumes at the first
# phase that is not "done", marks phases done one by one with a heartbeat, sets status DONE at the end.
param([string]$StateDir, [int]$SecondsPerPhase = 25)
$StateFile = Join-Path $StateDir "STATE.json"
$LogFile = Join-Path $StateDir "watchdog.log"
function Write-Log([string]$m) { Add-Content -Path $LogFile -Value ("{0:yyyy-MM-dd HH:mm:ss} [test-worker pid={1}] {2}" -f (Get-Date), $PID, $m) -Encoding UTF8 }
$st = Get-Content $StateFile -Raw -Encoding UTF8 | ConvertFrom-Json
$todo = @($st.phases | Where-Object { $_.status -ne "done" })
$doneCount = @($st.phases | Where-Object { $_.status -eq "done" }).Count
Write-Log "started; $doneCount phase(s) already done (not repeated); resuming at '$($todo[0].id)'"
foreach ($ph in $todo) {
    $ph.status = "in_progress"; $st.next_step = $ph.id; $st.heartbeat = (Get-Date).ToString("s")
    $st | ConvertTo-Json -Depth 6 | Set-Content $StateFile -Encoding UTF8
    Write-Log "working on '$($ph.id)'"
    Start-Sleep -Seconds $SecondsPerPhase
    $ph.status = "done"; $ph.runs = [int]$ph.runs + 1; $st.heartbeat = (Get-Date).ToString("s")
    $st | ConvertTo-Json -Depth 6 | Set-Content $StateFile -Encoding UTF8
    Write-Log "finished '$($ph.id)'"
}
$st.status = "DONE"; $st.next_step = "none"; $st.heartbeat = (Get-Date).ToString("s")
$st | ConvertTo-Json -Depth 6 | Set-Content $StateFile -Encoding UTF8
Write-Log "all phases done -> status DONE"
