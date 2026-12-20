param()
$ErrorActionPreference = 'Stop'
$v = New-Object -ComObject SAPI.SpVoice
$voices = $v.GetVoices()
$picked = $null
for ($i = 0; $i -lt $voices.Count; $i++) {
    $c = $voices.Item($i)
    $d = $c.GetDescription()
    if ($d -match 'Huihui|Yaoyao|Kangkang|Chinese') {
        if ($d -match 'Huihui') { $picked = $c; break }
        if (-not $picked) { $picked = $c }
    }
}
if ($picked) { $v.Voice = $picked }
if ($env:WHALE_TTS_RATE) { $v.Rate = [int]$env:WHALE_TTS_RATE }
$fs = New-Object -ComObject SAPI.SpFileStream
$fs.Format.Type = 22
$fs.Open($env:WHALE_TTS_OUT, 3, $false)
$v.AudioOutputStream = $fs
$v.Speak($env:WHALE_TTS_TEXT, 0) | Out-Null
$v.WaitUntilDone(15000) | Out-Null
Start-Sleep -Milliseconds 120
$fs.Close()
