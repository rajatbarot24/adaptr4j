##
## Host resource log for an experiment queue: every 10 s, total CPU %, available memory, the job
## currently running (from queue.log), and CPU % / memory of each component group (JVM services,
## Python controller, Locust, Prometheus). Writes <dir>\host.csv; exits when the queue completes.
## CPU % of a group is relative to the whole machine (all cores = 100 %).
## Started automatically by run_v2_queue.ps1 -variant v5.
##
param([string]$dir, [int]$interval = 10)

$csv   = Join-Path $dir "host.csv"
$qlog  = Join-Path $dir "queue.log"
$ramMB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1MB)
$cores = [Environment]::ProcessorCount
$groups = [ordered]@{ java = "java"; python = "python"; locust = "locust"; prometheus = "prometheus" }
$cols = ($groups.Keys | ForEach-Object { "${_}_cpu_pct,${_}_mb" }) -join ","
if (-not (Test-Path $csv)) { "time,job,cpu_pct,avail_mb,total_mb,$cols" | Set-Content $csv -Encoding ascii }

$started = Get-Date
$prev = @{}
foreach ($g in $groups.Keys) {
    $p = @(Get-Process -Name $groups[$g] -ErrorAction SilentlyContinue)
    $prev[$g] = ($p | ForEach-Object { $_.TotalProcessorTime.TotalSeconds } | Measure-Object -Sum).Sum
}
$prevT = Get-Date
while ($true) {
    try {
        $c = Get-Counter '\Processor(_Total)\% Processor Time', '\Memory\Available MBytes' -ErrorAction Stop
        $cpu = [math]::Round($c.CounterSamples[0].CookedValue, 1)
        $mem = [math]::Round($c.CounterSamples[1].CookedValue)
        $now = Get-Date; $dt = ($now - $prevT).TotalSeconds; $prevT = $now
        $vals = foreach ($g in $groups.Keys) {
            $p = @(Get-Process -Name $groups[$g] -ErrorAction SilentlyContinue)
            $sec = ($p | ForEach-Object { $_.TotalProcessorTime.TotalSeconds } | Measure-Object -Sum).Sum
            if (-not $sec) { $sec = 0 }
            $d = $sec - $prev[$g]; if ($d -lt 0) { $d = 0 }      # a process restarted between samples
            $prev[$g] = $sec
            $mb = [math]::Round((($p | Measure-Object WorkingSet64 -Sum).Sum) / 1MB)
            "{0},{1}" -f [math]::Round(100 * $d / ($dt * $cores), 1), $mb
        }
        $q = if (Test-Path $qlog) { @(Get-Content $qlog) } else { @() }
        $cur = ($q | Where-Object { $_ -match "=== " } | Select-Object -Last 1) -replace '^.*=== (\S+) .*$', '$1'
        "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss'),$cur,$cpu,$mem,$ramMB,$($vals -join ',')" | Add-Content $csv -Encoding ascii
        if ($q.Count -and ((Get-Item $qlog).LastWriteTime -gt $started) -and $q[-1] -match "queue complete") { break }
    } catch { }
    Start-Sleep $interval
}
