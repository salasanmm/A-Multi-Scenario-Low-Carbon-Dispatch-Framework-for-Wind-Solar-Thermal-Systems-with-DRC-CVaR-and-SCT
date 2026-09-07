$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = "C:\Users\Lenovo\.conda\envs\wzxx1\python.exe"
$LogDir = Join-Path $ProjectRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outLog = Join-Path $LogDir "ablation_controlled_fast_$stamp.out.log"
$errLog = Join-Path $LogDir "ablation_controlled_fast_$stamp.err.log"

function Run-Ablation {
    param(
        [string[]]$Modes,
        [int]$StartDay,
        [int]$EndDay,
        [int]$TimeLimit
    )

    $modeText = $Modes -join ", "
    "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Running modes: $modeText; days $StartDay-$EndDay; time_limit=${TimeLimit}s" | Tee-Object -FilePath $outLog -Append

    $args = @(
        "scripts\run_ablation.py",
        "--modes"
    ) + $Modes + @(
        "--start-day", "$StartDay",
        "--end-day", "$EndDay",
        "--time-limit", "$TimeLimit"
    )

    & $Python @args 1>> $outLog 2>> $errLog
}

Set-Location $ProjectRoot
"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Controlled ablation run started." | Tee-Object -FilePath $outLog -Append
"Output log: $outLog" | Tee-Object -FilePath $outLog -Append
"Error log: $errLog" | Tee-Object -FilePath $outLog -Append

# Keep the current reserve ablation at 300s and resume from the interrupted day.
Run-Ablation -Modes @("ablation_reserve") -StartDay 259 -EndDay 365 -TimeLimit 300

# Run the remaining ablations faster. Final paper statistics should use valid-day averages.
Run-Ablation -Modes @(
    "ablation_cvar",
    "ablation_carbon",
    "ablation_reserve_cvar",
    "ablation_reserve_carbon",
    "ablation_cvar_carbon"
) -StartDay 1 -EndDay 365 -TimeLimit 180

"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Controlled ablation run finished." | Tee-Object -FilePath $outLog -Append
