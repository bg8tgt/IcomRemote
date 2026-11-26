$paths = @(
  'E:\逆向rs\IcomRemote\dist_win7\IcomRemote_Setup_1.7.9.exe',
  'E:\逆向rs\IcomRemote\dist_win7\IcomRemote\IcomRemote.exe'
)
foreach ($p in $paths) {
  if (Test-Path $p) {
    $v = (Get-Item $p).VersionInfo
    Write-Output ("OK  " + $p + "  File=" + $v.FileVersion + "  Prod=" + $v.ProductVersion)
  } else { Write-Output ("MISS " + $p) }
}
