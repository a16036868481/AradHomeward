param(
    [Parameter(Mandatory=$true)][string]$SourceDirectory,
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [ValidateSet('net10.0','net9.0','net6.0')][string]$Framework = 'net10.0',
    [ValidateSet('x64','x64-compat')][string]$Variant = 'x64'
)
$ErrorActionPreference='Stop'
# Build the matching external login service with local desktop management APIs.
$source=(Resolve-Path -LiteralPath $SourceDirectory).Path
$output=[IO.Path]::GetFullPath($OutputDirectory)
$scratch=New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('arad-login-'+[Guid]::NewGuid().ToString('N')))
function Replace-One([string]$path,[string]$old,[string]$new) {
    $content=[IO.File]::ReadAllText($path)
    if(([regex]::Matches($content,[regex]::Escape($old))).Count -ne 1){throw "Unexpected login service source in $path"}
    [IO.File]::WriteAllText($path,$content.Replace($old,$new))
}
function Remove-Block([string]$path,[string]$pattern) {
    $content=[IO.File]::ReadAllText($path)
    $blocks=[regex]::Matches($content,$pattern)
    if($blocks.Count -ne 1){throw "Unexpected login service source in $path"}
    [IO.File]::WriteAllText($path,$content.Remove($blocks[0].Index,$blocks[0].Length))
}
try {
    Get-ChildItem -LiteralPath $source -File | Where-Object {$_.Name -ne 'RegistrationServer.GmPage.html'} | Copy-Item -Destination $scratch.FullName
    Copy-Item -LiteralPath (Join-Path $source 'Properties') -Destination $scratch.FullName -Recurse
    $project=Join-Path $scratch.FullName 'a12_registration_server.csproj'
    [xml]$spec=Get-Content -LiteralPath $project -Raw
    $spec.SelectSingleNode('//TargetFramework').InnerText=$Framework
    foreach($node in $spec.SelectNodes('//*[@Include="RegistrationServer.GmPage.html" or @Remove="RegistrationServer.GmPage.html"]')){
        [void]$node.ParentNode.RemoveChild($node)
    }
    $spec.Save($project)
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'LoginManagementPort.cs') -Destination $scratch.FullName
    $web=Join-Path $scratch.FullName 'GmWebServer.cs'
    Remove-Block $web '(?ms)^\tprivate static async Task Page\(HttpResponse response\)\r?\n\t\{.*?^\t\}\r?\n(?:\r?\n)?'
    Remove-Block $web '(?ms)^\t{3}if \(path == "/" && method == "GET"\)\r?\n\t{3}\{.*?^\t{3}\}\r?\n'
    Replace-One $web 'using System.Reflection;' ''
    Replace-One $web 'ListenAnyIP(8080)' 'Listen(System.Net.IPAddress.Loopback, LoginManagementPort.Value)'
    Replace-One $web 'Console.WriteLine("网页 GM：本机各 IP 的 8080 端口（仅本机来源可访问）")' 'Console.WriteLine("Local management port: " + LoginManagementPort.Value)'
    Replace-One $web '网页 GM 请求失败：' '本机管理请求失败：'
    Replace-One $web '网页请求处理失败。' '本机管理请求处理失败。'
    Replace-One $web '只允许从本机 GM 页面操作。' '只允许本机管理请求。'
    Replace-One $web '网页 GM 异常：' '本机管理接口异常：'
    Replace-One (Join-Path $scratch.FullName 'GmScheduler.cs') '网页 GM 定时任务：' '本机定时任务：'
    Replace-One (Join-Path $scratch.FullName 'GmWebAccessPolicy.cs') 'result.Port != 8080' 'result.Port != LoginManagementPort.Value'
    $program=Join-Path $scratch.FullName 'Program.cs'
    Replace-One $program '网页 GM 启动失败：' '本机管理接口启动失败：'
    Replace-One $program 'Architecture = RuntimeInformation.ProcessArchitecture.ToString(),' 'ConfigurableManagementPort = true, DesktopManagementOnly = true, Architecture = RuntimeInformation.ProcessArchitecture.ToString(),'
    $dest=Join-Path $output $Variant
    # The legacy apphost does not opt into CET on Windows without QueueUserAPC2.
    $cet=if($Variant -eq 'x64-compat'){'false'}else{'true'}
    dotnet publish $project -c Release -r win-x64 --source 'https://api.nuget.org/v3/index.json' --self-contained true -p:PlatformTarget=x64 -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:DebugType=None -p:DebugSymbols=false "-p:CETCompat=$cet" -o $dest --nologo
    if($LASTEXITCODE -ne 0){throw "Login backend build failed: $Framework $Variant"}
} finally {
    $temporaryRoot=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')+'\'
    $resolved=(Resolve-Path -LiteralPath $scratch.FullName).Path
    if($resolved.StartsWith($temporaryRoot,[StringComparison]::OrdinalIgnoreCase) -and (Split-Path -Leaf $resolved) -match '^arad-login-[0-9a-f]{32}$'){Remove-Item -LiteralPath $resolved -Recurse -Force}
}
