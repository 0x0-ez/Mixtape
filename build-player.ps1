$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$ProgressPreference = 'SilentlyContinue'
$version = '1.0.4443.33'
$sdk = "build/webview-$version"
if (!(Test-Path "$sdk/lib/net462/Microsoft.Web.WebView2.Core.dll")) {
    New-Item -ItemType Directory -Force build | Out-Null
    Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile build/webview-sdk.zip
    Expand-Archive build/webview-sdk.zip $sdk -Force
}
New-Item -ItemType Directory -Force build/player | Out-Null
if (!(Test-Path build/meter/lib/net35/NAudio.dll)) {
    Invoke-WebRequest https://api.nuget.org/v3-flatcontainer/naudio/1.10.0/naudio.1.10.0.nupkg -OutFile build/meter.zip
    Expand-Archive build/meter.zip build/meter -Force
}
if (!(Test-Path build/player/NAudio-license.txt)) {
    Invoke-WebRequest 'https://raw.githubusercontent.com/naudio/NAudio/v1.10.0/license.txt' -OutFile build/player/NAudio-license.txt
}
Copy-Item build/meter/lib/net35/NAudio.dll build/player -Force
Copy-Item "$sdk/LICENSE.txt" build/player/WebView2-LICENSE.txt -Force
Copy-Item "$sdk/NOTICE.txt" build/player/WebView2-NOTICE.txt -Force
Copy-Item "$sdk/lib/net462/Microsoft.Web.WebView2.Core.dll","$sdk/runtimes/win-x64/native/WebView2Loader.dll" build/player -Force
& "$env:WINDIR/Microsoft.NET/Framework64/v4.0.30319/csc.exe" /nologo /platform:x64 /target:exe /out:build/player/Player.exe /reference:build/player/NAudio.dll /reference:build/player/Microsoft.Web.WebView2.Core.dll Player.cs
exit $LASTEXITCODE
