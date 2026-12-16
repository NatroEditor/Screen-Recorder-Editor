$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$file = Join-Path $env:TEMP ('AppRecorder-Python-' + [guid]::NewGuid().ToString() + '.exe')
try {
    $uri = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
    $request = [Net.HttpWebRequest]::Create($uri)
    $response = $request.GetResponse()
    try {
        $total = $response.ContentLength
        $stream = $response.GetResponseStream()
        $output = [IO.File]::Create($file)
        try {
            $buffer = New-Object byte[] 65536
            $received = [long]0
            $last = -1
            while (($n = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $output.Write($buffer, 0, $n)
                $received += $n
                if ($total -gt 0) {
                    $percent = [int][Math]::Floor(100.0 * $received / $total)
                    if ($percent -ge ($last + 5) -or ($percent -eq 100 -and $last -ne 100)) {
                        $overall = 5 + [int][Math]::Floor($percent * 0.25)
                        Write-Host ('[{0}% setup] Python download: {1}%' -f $overall, $percent)
                        $last = $percent
                    }
                }
            }
            if ($total -gt 0 -and $received -ne $total) { throw 'Incomplete installer download.' }
        } finally { $output.Dispose(); $stream.Dispose() }
    } finally { $response.Dispose() }
    Write-Host '[30% setup] Verifying installer signature...'
    $sig = Get-AuthenticodeSignature -LiteralPath $file
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'Python installer signature could not be verified.' }
    Write-Host '[35% setup] Official installer verified. Installing Python...'
    $target = 'TargetDir=' + [char]34 + $env:APPREC_RUNTIME + [char]34
    $log = '/log ' + [char]34 + (Join-Path $env:APPREC_HOME 'python-install.log') + [char]34
    $p = Start-Process -FilePath $file -ArgumentList @('/quiet','InstallAllUsers=0','Include_launcher=0','Include_tcltk=1','Include_pip=1','Include_test=0','Include_doc=0','PrependPath=0','AssociateFiles=0','Shortcuts=0',$target,$log) -PassThru
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while (-not $p.WaitForExit(5000)) {
        Write-Host ('[35% setup] Installing Python... {0}s elapsed (installer does not report a percentage)' -f [int]$timer.Elapsed.TotalSeconds)
    }
    if ($p.ExitCode -ne 0) { throw ('Python installer returned ' + $p.ExitCode + '. See python-install.log.') }
    if (-not (Test-Path (Join-Path $env:APPREC_RUNTIME 'python.exe'))) { throw 'Python was not found at the expected installation path.' }
    Write-Host '[55% setup] Python installation complete.'
} catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }
finally { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue }
