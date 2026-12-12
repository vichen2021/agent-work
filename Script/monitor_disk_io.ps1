[CmdletBinding()]
param(
    [ValidateRange(0.01, 100)]
    [double]$ThresholdPercent = 80,

    [ValidateRange(1, 3600)]
    [int]$PollIntervalSeconds = 1,

    [ValidateRange(1, 86400)]
    [int]$RecordIntervalSeconds = 10,

    [ValidateRange(1, 50)]
    [int]$TopCount = 5,

    [string]$LogDirectory = (Join-Path (Split-Path $PSScriptRoot -Parent) '日志\磁盘监听')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not ('DiskIoNative' -as [type])) {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class DiskIoNative
{
    public const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;

    [StructLayout(LayoutKind.Sequential)]
    public struct IO_COUNTERS
    {
        public ulong ReadOperationCount;
        public ulong WriteOperationCount;
        public ulong OtherOperationCount;
        public ulong ReadTransferCount;
        public ulong WriteTransferCount;
        public ulong OtherTransferCount;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern IntPtr OpenProcess(uint access, bool inheritHandle, int processId);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool GetProcessIoCounters(IntPtr processHandle, out IO_COUNTERS counters);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool QueryFullProcessImageName(
        IntPtr processHandle,
        int flags,
        StringBuilder executablePath,
        ref int size);

    [DllImport("kernel32.dll")]
    public static extern bool CloseHandle(IntPtr handle);
}
'@
}

function New-DiskCounters {
    $category = [System.Diagnostics.PerformanceCounterCategory]::new('PhysicalDisk')
    $instanceNames = @($category.GetInstanceNames() | Where-Object { $_ -ne '_Total' })

    if ($instanceNames.Count -eq 0) {
        $instanceNames = @('_Total')
    }

    $counters = foreach ($instanceName in $instanceNames) {
        $counter = [System.Diagnostics.PerformanceCounter]::new(
            'PhysicalDisk',
            '% Disk Time',
            $instanceName,
            $true
        )
        $null = $counter.NextValue()
        $counter
    }

    return @($counters)
}

function Get-DiskActivity {
    param(
        [Parameter(Mandatory)]
        [System.Diagnostics.PerformanceCounter[]]$Counters
    )

    $result = foreach ($counter in $Counters) {
        try {
            $value = [math]::Min(100, [math]::Max(0, $counter.NextValue()))
            [pscustomobject]@{
                name           = $counter.InstanceName
                active_percent = [math]::Round($value, 2)
            }
        }
        catch {
            Write-Warning "读取磁盘计数器失败：$($counter.InstanceName)，$($_.Exception.Message)"
        }
    }

    return @($result)
}

function Get-ProcessIoSnapshot {
    $snapshot = @{}

    foreach ($process in Get-Process -ErrorAction SilentlyContinue) {
        $handle = [DiskIoNative]::OpenProcess(
            [DiskIoNative]::PROCESS_QUERY_LIMITED_INFORMATION,
            $false,
            $process.Id
        )

        if ($handle -eq [IntPtr]::Zero) {
            continue
        }

        try {
            $counters = [DiskIoNative+IO_COUNTERS]::new()
            if ([DiskIoNative]::GetProcessIoCounters($handle, [ref]$counters)) {
                $snapshot[$process.Id] = [pscustomobject]@{
                    Name       = $process.ProcessName
                    ReadBytes  = $counters.ReadTransferCount
                    WriteBytes = $counters.WriteTransferCount
                }
            }
        }
        finally {
            $null = [DiskIoNative]::CloseHandle($handle)
        }
    }

    return $snapshot
}

function Get-ExecutablePath {
    param([int]$ProcessId)

    $handle = [DiskIoNative]::OpenProcess(
        [DiskIoNative]::PROCESS_QUERY_LIMITED_INFORMATION,
        $false,
        $ProcessId
    )

    if ($handle -eq [IntPtr]::Zero) {
        return $null
    }

    try {
        $capacity = 32768
        $path = [System.Text.StringBuilder]::new($capacity)
        if ([DiskIoNative]::QueryFullProcessImageName($handle, 0, $path, [ref]$capacity)) {
            return $path.ToString()
        }
    }
    finally {
        $null = [DiskIoNative]::CloseHandle($handle)
    }

    return $null
}

function Get-TopProcessIo {
    param(
        [Parameter(Mandatory)]
        [hashtable]$PreviousSnapshot,

        [Parameter(Mandatory)]
        [hashtable]$CurrentSnapshot,

        [Parameter(Mandatory)]
        [double]$ElapsedSeconds,

        [Parameter(Mandatory)]
        [int]$Count
    )

    $rates = foreach ($processId in $CurrentSnapshot.Keys) {
        if (-not $PreviousSnapshot.ContainsKey($processId)) {
            continue
        }

        $previous = $PreviousSnapshot[$processId]
        $current = $CurrentSnapshot[$processId]
        $readDelta = [double]$current.ReadBytes - [double]$previous.ReadBytes
        $writeDelta = [double]$current.WriteBytes - [double]$previous.WriteBytes

        if ($readDelta -lt 0 -or $writeDelta -lt 0) {
            continue
        }

        $readRate = $readDelta / $ElapsedSeconds
        $writeRate = $writeDelta / $ElapsedSeconds

        if (($readRate + $writeRate) -le 0) {
            continue
        }

        [pscustomobject]@{
            ProcessId   = [int]$processId
            ProcessName = $current.Name
            ReadRate    = $readRate
            WriteRate   = $writeRate
            TotalRate   = $readRate + $writeRate
        }
    }

    $topRates = @($rates | Sort-Object TotalRate -Descending | Select-Object -First $Count)
    $result = foreach ($rate in $topRates) {
        $process = Get-Process -Id $rate.ProcessId -ErrorAction SilentlyContinue

        [pscustomobject]@{
            process_name        = $rate.ProcessName
            pid                 = $rate.ProcessId
            read_bytes_per_sec  = [math]::Round($rate.ReadRate)
            write_bytes_per_sec = [math]::Round($rate.WriteRate)
            total_bytes_per_sec = [math]::Round($rate.TotalRate)
            cpu_seconds         = if ($process) { [math]::Round($process.CPU, 2) } else { $null }
            working_set_bytes   = if ($process) { $process.WorkingSet64 } else { $null }
            executable_path     = Get-ExecutablePath -ProcessId $rate.ProcessId
            start_time          = if ($process) {
                try { $process.StartTime.ToString('o') } catch { $null }
            }
            else {
                $null
            }
        }
    }

    return @($result)
}

function Write-MonitorRecord {
    param(
        [Parameter(Mandatory)]
        [object[]]$DiskActivity,

        [Parameter(Mandatory)]
        [AllowEmptyCollection()]
        [object[]]$Processes,

        [Parameter(Mandatory)]
        [double]$ElapsedSeconds
    )

    $triggerDisk = $DiskActivity | Sort-Object active_percent -Descending | Select-Object -First 1
    $now = Get-Date
    $record = [ordered]@{
        timestamp               = $now.ToString('o')
        threshold_percent       = $ThresholdPercent
        sample_elapsed_seconds  = [math]::Round($ElapsedSeconds, 3)
        trigger_disk            = $triggerDisk
        disks                   = @($DiskActivity)
        processes               = @($Processes)
    }

    $logFile = Join-Path $LogDirectory ($now.ToString('yyyy-MM-dd') + '.jsonl')
    $json = $record | ConvertTo-Json -Depth 6 -Compress
    Add-Content -LiteralPath $logFile -Value $json -Encoding utf8

    Write-Host "[$($now.ToString('yyyy-MM-dd HH:mm:ss'))] 磁盘 $($triggerDisk.name) 活动率 $($triggerDisk.active_percent)%"
    $Processes |
        Select-Object process_name, pid,
            @{Name = 'read_MBps'; Expression = { [math]::Round($_.read_bytes_per_sec / 1MB, 2) } },
            @{Name = 'write_MBps'; Expression = { [math]::Round($_.write_bytes_per_sec / 1MB, 2) } },
            @{Name = 'total_MBps'; Expression = { [math]::Round($_.total_bytes_per_sec / 1MB, 2) } },
            executable_path |
        Format-Table -AutoSize | Out-Host
    Write-Host "日志：$logFile"
}

$diskCounters = @()

try {
    New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null
    $diskCounters = New-DiskCounters
    $previousSnapshot = Get-ProcessIoSnapshot
    $previousSampleTime = [DateTime]::UtcNow
    $isRecording = $false
    $nextRecordTime = [DateTime]::MinValue

    Write-Host "磁盘 I/O 监听已启动。阈值：$ThresholdPercent%，记录间隔：$RecordIntervalSeconds 秒。"
    Write-Host "按 Ctrl+C 停止。日志目录：$LogDirectory"

    while ($true) {
        Start-Sleep -Seconds $PollIntervalSeconds

        $currentSnapshot = Get-ProcessIoSnapshot
        $currentSampleTime = [DateTime]::UtcNow
        $elapsedSeconds = ($currentSampleTime - $previousSampleTime).TotalSeconds
        $diskActivity = Get-DiskActivity -Counters $diskCounters

        if ($diskActivity.Count -eq 0) {
            $previousSnapshot = $currentSnapshot
            $previousSampleTime = $currentSampleTime
            continue
        }

        $maximumActivity = ($diskActivity | Measure-Object active_percent -Maximum).Maximum
        $isAboveThreshold = $maximumActivity -ge $ThresholdPercent

        if ($isAboveThreshold) {
            $shouldRecord = (-not $isRecording) -or ($currentSampleTime -ge $nextRecordTime)
            if ($shouldRecord -and $elapsedSeconds -gt 0) {
                $topProcesses = @(Get-TopProcessIo `
                    -PreviousSnapshot $previousSnapshot `
                    -CurrentSnapshot $currentSnapshot `
                    -ElapsedSeconds $elapsedSeconds `
                    -Count $TopCount)

                try {
                    Write-MonitorRecord `
                        -DiskActivity $diskActivity `
                        -Processes $topProcesses `
                        -ElapsedSeconds $elapsedSeconds
                }
                catch {
                    Write-Error "写入监听日志失败：$($_.Exception.Message)" -ErrorAction Continue
                }

                $nextRecordTime = $currentSampleTime.AddSeconds($RecordIntervalSeconds)
            }
        }
        else {
            $nextRecordTime = [DateTime]::MinValue
        }

        $isRecording = $isAboveThreshold
        $previousSnapshot = $currentSnapshot
        $previousSampleTime = $currentSampleTime
    }
}
finally {
    foreach ($counter in $diskCounters) {
        $counter.Dispose()
    }
}
