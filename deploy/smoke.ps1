param([PSCredential]$Credential)
$ErrorActionPreference = 'Stop'
$baseUrl = 'https://video.ardakaratas.com.tr/indir/api'
if(!$Credential){$Credential=Get-Credential -Message 'Onaylı video üyeliğinin e-posta adresi ve şifresi'}
$panelPassword=$Credential.GetNetworkCredential().Password
$samples = @(
    @{ Platform = 'YouTube'; Url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw' },
    @{ Platform = 'X'; Url = 'https://twitter.com/BrooklynNets/status/1349794411333394432' },
    @{ Platform = 'TikTok'; Url = 'https://www.tiktok.com/@patroxofficial/video/6742501081818877190' },
    @{ Platform = 'Instagram'; Url = 'https://www.instagram.com/reel/Chunk8-jurw/' }
)
foreach ($sample in $samples) {
    Invoke-RestMethod -Uri "$baseUrl/login" -Method Post -ContentType 'application/json' -Body (@{email=$Credential.UserName;password=$panelPassword;remember=$false}|ConvertTo-Json) -SessionVariable taskSession | Out-Null
    $created = Invoke-RestMethod -Uri "$baseUrl/inspect" -Method Post -ContentType 'application/json' -Body (@{url=$sample.Url}|ConvertTo-Json) -WebSession $taskSession
    $deadline = (Get-Date).AddSeconds(130)
    do {
        Start-Sleep -Seconds 2
        $job = Invoke-RestMethod -Uri "$baseUrl/jobs/$($created.id)" -WebSession $taskSession
    } while ($job.status -in @('queued','inspecting') -and (Get-Date) -lt $deadline)
    Write-Output "$($sample.Platform): status=$($job.status) title=$($job.title) error=$($job.error)"
    if ($job.status -eq 'ready') {
        Invoke-RestMethod -Uri "$baseUrl/jobs/$($created.id)/download" -Method Post -ContentType 'application/json' -Body (@{quality=$job.qualities[0]}|ConvertTo-Json) -WebSession $taskSession | Out-Null
        $deadline = (Get-Date).AddSeconds(180)
        do {
            Start-Sleep -Seconds 2
            $job = Invoke-RestMethod -Uri "$baseUrl/jobs/$($created.id)" -WebSession $taskSession
        } while ($job.status -in @('queued','downloading') -and (Get-Date) -lt $deadline)
        Write-Output "$($sample.Platform): download=$($job.status) bytes=$($job.size) error=$($job.error) job=$($created.id)"
        if ($job.status -eq 'complete') {
            $result = Invoke-WebRequest -Uri "$baseUrl/jobs/$($created.id)/file" -WebSession $taskSession -OutFile (Join-Path $PSScriptRoot 'smoke-video.mp4') -PassThru
            Write-Output "$($sample.Platform): file-http=$($result.StatusCode) bytes=$((Get-Item (Join-Path $PSScriptRoot 'smoke-video.mp4')).Length)"
        }
    }
}
