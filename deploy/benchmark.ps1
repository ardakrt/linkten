param([switch]$Auto, [PSCredential]$Credential)
$ErrorActionPreference='Stop'
$baseUrl='https://video.ardakaratas.com.tr/indir/api'
if(!$Credential){$Credential=Get-Credential -Message 'Onaylı video üyeliğinin e-posta adresi ve şifresi'}
$panelPassword=$Credential.GetNetworkCredential().Password
foreach($sample in @(@{name='YouTube';url='https://www.youtube.com/watch?v=jNQXAC9IVRw'},@{name='Instagram';url='https://www.instagram.com/reel/Chunk8-jurw/'})) {
 Invoke-RestMethod "$baseUrl/login" -Method Post -ContentType 'application/json' -Body (@{email=$Credential.UserName;password=$panelPassword;remember=$false}|ConvertTo-Json) -SessionVariable taskSession | Out-Null
 $watch=[Diagnostics.Stopwatch]::StartNew();$infoMs=$null
 $body=@{url=$sample.url};if($Auto){$body.quality='best'}
 $created=Invoke-RestMethod "$baseUrl/inspect" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json) -WebSession $taskSession
 do {
  Start-Sleep -Milliseconds 250
  $job=Invoke-RestMethod "$baseUrl/jobs/$($created.id)" -WebSession $taskSession
  if($job.status -eq 'ready' -and !$Auto){$infoMs=$watch.ElapsedMilliseconds;Invoke-RestMethod "$baseUrl/jobs/$($created.id)/download" -Method Post -ContentType 'application/json' -Body '{"quality":"best"}' -WebSession $taskSession | Out-Null}
 }while($job.status -notin @('complete','error') -and $watch.Elapsed.TotalSeconds -lt 150)
 $watch.Stop()
 if($job.status -eq 'complete') {
  $download=Invoke-WebRequest "$baseUrl/jobs/$($created.id)/file" -UseBasicParsing -WebSession $taskSession -OutFile (Join-Path $env:TEMP 'video-perf-proof.mp4') -PassThru
  [pscustomobject]@{platform=$sample.name;status=$job.status;info_ms=$infoMs;total_ms=$watch.ElapsedMilliseconds;bytes=$job.size;file_http=$download.StatusCode;job=$created.id;timings=$job.timings}|ConvertTo-Json -Compress
 }else{[pscustomobject]@{platform=$sample.name;status=$job.status;total_ms=$watch.ElapsedMilliseconds;error=$job.error}|ConvertTo-Json -Compress}
}
