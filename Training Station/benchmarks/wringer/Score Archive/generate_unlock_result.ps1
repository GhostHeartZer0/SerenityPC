$archivePath = "C:\Users\ccrg6\Desktop\Hub\Serenities\Environment M\Training Station\benchmarks\wringer\Score Archive"
$outputPath = Join-Path $archivePath "PrefillUnlockResults.md"

function Get-NormalizedModelName([string]$name) {
    $n = $name -replace '(\.gguf)?_report.*$', ''
    $n = $n -replace '\.gguf$', ''
    $n = $n -replace '_(?:L|U)$', ''
    $n = $n -replace '_mass\d+(?:v\d+)?$', ''
    $n = $n -replace '[_-]Doc(?:tored)?$', ''
    $n = $n -replace '[_-]it(?=[_-]|$)', ''
    return $n.Trim('_-')
}

function Get-Family([string]$normName) {
    if ($normName -match 'E2B') { return "E2B" }
    if ($normName -match 'E4B') { return "E4B" }
    if ($normName -match '12B') { return "12B" }
    if ($normName -match '26B.*heretic|heretic.*26B') { return "26B-Heretic" }
    if ($normName -match '26B') { return "26B" }
    return "Other"
}

$speedLinePattern = '(?im)^-\s*\*\*Speed\*\*:\s*Prefill:\s*(\d+(?:\.\d+)?)\s*t/s\s*\|\s*Decode:\s*(\d+(?:\.\d+)?)\s*t/s\s*\|\s*(?:Overall|Total):\s*(\d+(?:\.\d+)?)\s*t/s'

# Layout mapping:
#   Iteration 03L         -> Locked Standard Wringer (8-lvl)
#   Iteration 03L - mass4 -> Locked Massive Context (4-lvl)
#   Iteration 03U         -> Unlocked Standard Wringer (8-lvl)
#   Iteration 03U - mass4 -> Unlocked Massive Context (4-lvl)
$iterDirs = Get-ChildItem -Path $archivePath -Directory -Filter "Iteration 03*"

$allData = foreach ($iterDir in $iterDirs) {
    $iterName = $iterDir.Name
    if ($iterName -match '^Iteration\s+03U(?:\s*-\s*mass4)?$') {
        $isUnlocked = $true
    }
    elseif ($iterName -match '^Iteration\s+03L(?:\s*-\s*mass4)?$') {
        $isUnlocked = $false
    }
    else {
        continue
    }
    $isMass4Folder = ($iterName -match 'mass4')

    $files = Get-ChildItem -Path $iterDir.FullName -Filter "*report*.md" -Recurse |
    Where-Object { $_.Name -notmatch '^(wsp_loop|wsp_v2)|_persona_report\.md$' }

    foreach ($file in $files) {
        $rawContent = Get-Content -Path $file.FullName -Raw
        $runType = if ($isMass4Folder) { "massive_context" } else { "standard_wringer" }

        $normModelName = Get-NormalizedModelName $file.BaseName
        $family = Get-Family $normModelName

        $speedMatches = [regex]::Matches($rawContent, $speedLinePattern)
        foreach ($m in $speedMatches) {
            [PSCustomObject]@{
                Folder     = $iterName
                Model      = $file.BaseName
                NormModel  = $normModelName
                Family     = $family
                RunType    = $runType
                Prefill    = [double]$m.Groups[1].Value
                Decode     = [double]$m.Groups[2].Value
                Overall    = [double]$m.Groups[3].Value
                IsUnlocked = $isUnlocked
            }
        }
    }
}

$primaryFamilies = @("E2B", "E4B", "12B", "26B", "26B-Heretic")
$extraFamilies = @($allData | Where-Object { $_.Family -notin $primaryFamilies } | Select-Object -ExpandProperty Family -Unique | Sort-Object)
$families = $primaryFamilies + $extraFamilies

$runTypes = @(
    @{ Key = "standard_wringer"; Label = "Standard Wringer (8-lvl)" },
    @{ Key = "massive_context"; Label = "Massive Context (4-lvl)" }
)

$tableHeader = @(
    "| Model | Run Type | Locked Prefill Avg (t/s) | Unlocked Prefill Avg (t/s) | Change (+-%) | Locked Range (Min-Max) | Unlocked Range (Min-Max) | Locked Overall Avg | Unlocked Overall Avg |"
    "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
)

$reportLines = @("# RTX 3050 6GB OC GPU-Unlock Prefill Comparison")

foreach ($fam in $families) {
    $famData = @($allData | Where-Object { $_.Family -eq $fam })

    $modelsInFamily = @($famData | Select-Object -ExpandProperty NormModel -Unique | Sort-Object)
    if ($modelsInFamily.Count -eq 0) {
        $modelsInFamily = @("(pending)")
    }

    $rows = foreach ($m in $modelsInFamily) {
        foreach ($rt in $runTypes) {
            $rtKey = $rt.Key
            $rtLabel = $rt.Label

            $unlockedRuns = @($famData | Where-Object { $_.NormModel -eq $m -and $_.RunType -eq $rtKey -and $_.IsUnlocked })
            $lockedRuns = @($famData | Where-Object { $_.NormModel -eq $m -and $_.RunType -eq $rtKey -and -not $_.IsUnlocked })

            # Format Locked metrics
            if ($lockedRuns.Count -gt 0) {
                $lStats = $lockedRuns | Measure-Object Prefill -Average -Minimum -Maximum
                $lAvgPrefill = $lStats.Average
                $lPrefillStr = $lAvgPrefill.ToString('F2')
                $lRangeStr = "$($lStats.Minimum.ToString('F2')) - $($lStats.Maximum.ToString('F2'))"

                $lValidOverall = @($lockedRuns | Where-Object { $null -ne $_.Overall })
                $lOverallStr = if ($lValidOverall.Count -gt 0) {
                    (($lValidOverall | Measure-Object Overall -Average).Average).ToString('F2')
                }
                else { "N/A" }
            }
            else {
                $lAvgPrefill = $null
                $lPrefillStr = "N/A"
                $lRangeStr = "N/A"
                $lOverallStr = "N/A"
            }

            # Format Unlocked metrics
            if ($unlockedRuns.Count -gt 0) {
                $uStats = $unlockedRuns | Measure-Object Prefill -Average -Minimum -Maximum
                $uAvgPrefill = $uStats.Average
                $uRangeStr = "$($uStats.Minimum.ToString('F2')) - $($uStats.Maximum.ToString('F2'))"

                $uValidOverall = @($unlockedRuns | Where-Object { $null -ne $_.Overall })
                $uOverallStr = if ($uValidOverall.Count -gt 0) {
                    (($uValidOverall | Measure-Object Overall -Average).Average).ToString('F2')
                }
                else { "N/A" }

                if ($null -ne $lAvgPrefill -and $lAvgPrefill -gt 0) {
                    $diff = $uAvgPrefill - $lAvgPrefill
                    $percentChange = ($diff / $lAvgPrefill) * 100
                    $sign = if ($diff -ge 0) { "+" } else { "-" }
                    $changeStr = "$sign$([Math]::Abs($percentChange).ToString('F2'))%"
                    $uPrefillStr = if ($uAvgPrefill -gt $lAvgPrefill) { "**$($uAvgPrefill.ToString('F2'))**" } else { $uAvgPrefill.ToString('F2') }
                }
                else {
                    $changeStr = "N/A"
                    $uPrefillStr = $uAvgPrefill.ToString('F2')
                }
            }
            else {
                $uPrefillStr = "N/A"
                $changeStr = "N/A"
                $uRangeStr = "N/A"
                $uOverallStr = "N/A"
            }

            "| $m | $rtLabel | $lPrefillStr | $uPrefillStr | $changeStr | $lRangeStr | $uRangeStr | $lOverallStr | $uOverallStr |"
        }
    }

    $reportLines += "`n## Family: $fam`n"
    $reportLines += $tableHeader
    $reportLines += $rows
}

$reportLines -join "`n" | Out-File -FilePath $outputPath -Encoding utf8
Write-Output "Report generated successfully at: $outputPath"