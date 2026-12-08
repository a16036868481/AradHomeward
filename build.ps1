param([Parameter(Mandatory=$true)][string]$InstallRoot,[string]$ClientRuntime,[switch]$Windows7Runtime,[string]$LoginBackends)
$ErrorActionPreference='Stop'
$taskInstall=[IO.Path]::GetFullPath($InstallRoot)
$taskCompiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$taskManifest=Join-Path $PSScriptRoot 'trainer\desktop\app.manifest'
$taskIcon=Join-Path $taskInstall 'DNF60_ACT12\ACT12\DNF.ico'
if(!(Test-Path -LiteralPath (Join-Path $taskInstall 'DNF60_ACT12\ACT12\LegacyLauncher.exe'))){throw 'InstallRoot must point to the root of a fully extracted flat release.'}
if($Windows7Runtime -and !(Test-Path -LiteralPath (Join-Path $taskInstall 'runtime\python\python38._pth'))){
    throw 'Stage the Windows 7 Python runtime before building this variant.'
}
& (Join-Path $taskInstall 'runtime\python\python.exe') -B (Join-Path $PSScriptRoot 'setup\localization\repair_shared_sprites.py') $taskInstall
if($LASTEXITCODE-ne 0){throw 'Shared sprite build failed.'}
function Apply-NativeSettingsFixes {
    & (Join-Path $taskInstall 'runtime\python\python.exe') -B (Join-Path $PSScriptRoot 'setup\portable\fix_native_settings.py') $taskInstall
    if($LASTEXITCODE-ne 0){throw 'ACT12 native gameplay fixes failed.'}
}
$taskGiftReady=Test-Path -LiteralPath (Join-Path $taskInstall 'setup\gift-repair.json')
if($taskGiftReady){
    Apply-NativeSettingsFixes
}else{
    & (Join-Path $taskInstall 'runtime\python\python.exe') -B (Join-Path $PSScriptRoot 'setup\portable\fix_population_settings.py') $taskInstall
    if($LASTEXITCODE-ne 0){throw 'ACT12 server patch failed.'}
}
$taskDefine=if($Windows7Runtime){'/define:PORTABLE,WINDOWS7_RUNTIME'}else{'/define:PORTABLE'}
$taskCommon=@('/nologo','/target:winexe','/platform:anycpu',$taskDefine,"/win32icon:$taskIcon","/win32manifest:$taskManifest",'/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll','/reference:System.Web.Extensions.dll')
$taskPortable=Join-Path $PSScriptRoot 'setup\portable'
$taskProgramPaths=Join-Path $taskPortable 'InstallPrograms.cs'
$taskGamepadSource=Join-Path $PSScriptRoot 'setup\gamepad'
$taskGamepadRuntime=Join-Path $taskInstall 'runtime\gamepad'
$taskGamepadArchive=Join-Path $taskGamepadSource 'SDL2-2.32.10-win32-x64.zip'
if((Get-FileHash -LiteralPath $taskGamepadArchive -Algorithm SHA256).Hash.ToLowerInvariant() -ne '6cf9706eefd0a4a06dc764007934d428afaf029fabdd408a9e646048c91e18fb'){
    throw 'SDL2 controller runtime archive does not match the pinned release.'
}
if((Get-FileHash -LiteralPath (Join-Path $taskGamepadSource 'gamecontrollerdb.txt') -Algorithm SHA256).Hash.ToLowerInvariant() -ne '0ed3f6b0d4eee170fb63e6ad6901bc6587418fbd5ba99a691284a7daeec7effb'){
    throw 'Controller mappings do not match the pinned database revision.'
}
[IO.Directory]::CreateDirectory($taskGamepadRuntime) | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
$taskSdlZip=[IO.Compression.ZipFile]::OpenRead($taskGamepadArchive)
try{[IO.Compression.ZipFileExtensions]::ExtractToFile($taskSdlZip.GetEntry('SDL2.dll'),(Join-Path $taskGamepadRuntime 'SDL2.dll'),$true)}
finally{$taskSdlZip.Dispose()}
foreach($taskAsset in @('gamecontrollerdb.txt','SDL2-LICENSE.txt','SDL_GameControllerDB-LICENSE.txt','dependencies.json')){
    Copy-Item -LiteralPath (Join-Path $taskGamepadSource $taskAsset) -Destination $taskGamepadRuntime
}
$taskServer=Join-Path $taskInstall 'DNF60_ACT12\ACT12_Server'
Copy-Item -LiteralPath (Join-Path $taskPortable 'sp_table.etc') -Destination $taskServer
foreach($taskCheck in @('win10_compat_check.ps1','login_version_check.ps1')){
    $script=[IO.File]::ReadAllText((Join-Path $taskPortable $taskCheck))
    [IO.File]::WriteAllText((Join-Path $taskServer $taskCheck),$script,[Text.UTF8Encoding]::new($true))
}
$loginHashes=@{}
$variants=if($Windows7Runtime){@('x64-compat')}else{@('x64','x64-compat')}
foreach($variant in $variants){
    $folder=if($variant -eq 'x64'){'login_service'}else{'login_service_x64_compat'}
    $loginDir=Join-Path $taskServer $folder
    if($LoginBackends){
        $backendExe=Join-Path $LoginBackends "$variant\a12_registration_server.exe"
        if(Test-Path -LiteralPath $backendExe -PathType Leaf){
            [IO.Directory]::CreateDirectory($loginDir) | Out-Null
            Copy-Item -LiteralPath $backendExe -Destination $loginDir
        }
    }
    $sqlite=Join-Path $loginDir 'a12_sqlite3.dll'
    if(!(Test-Path -LiteralPath $sqlite -PathType Leaf) -and $variant -eq 'x64-compat'){
        Copy-Item -LiteralPath (Join-Path $taskServer 'login_service\a12_sqlite3.dll') -Destination $sqlite
    }
    $loginExe=Join-Path $loginDir 'a12_registration_server.exe'
    $runtimeInfo=& $loginExe --runtime-info
    if($LASTEXITCODE -ne 0){throw "Could not inspect the login backend for $variant."}
    $runtime=($runtimeInfo -join [Environment]::NewLine) | ConvertFrom-Json
    if($runtime.Bitness -ne 64 -or $runtime.DesktopManagementOnly -ne $true){
        throw "Rebuild the desktop-only login backend for $variant with setup/portable/build-login-backend.ps1 and pass -LoginBackends."
    }
    $hashes=@{}
    foreach($file in @('a12_registration_server.exe','a12_sqlite3.dll')){$hashes[$file]=(Get-FileHash -LiteralPath (Join-Path $loginDir $file) -Algorithm SHA256).Hash}
    $loginHashes[$variant]=$hashes
}
[IO.File]::WriteAllText((Join-Path $taskServer 'login_version_manifest.json'),($loginHashes | ConvertTo-Json -Depth 3),[Text.UTF8Encoding]::new($false))
$taskLegacyUi=@(
    'trainer/index.html','trainer/app.js','trainer/style.css',
    'DNF60_ACT12/ACT12_Server/网页GM使用说明.txt',
    'DNF60_ACT12/ACT12_Server/打开网页GM.cmd',
    'DNF60_ACT12/ACT12_Server/启动游戏服务.cmd',
    'DNF60_ACT12/ACT12_Server/启动登录服务.cmd',
    'DNF60_ACT12/ACT12_Server/Win7兼容检查.cmd',
    'DNF60_ACT12/ACT12_Server/旧版Win10兼容检查.cmd',
    'DNF60_ACT12/ACT12_Server/a12_compat_launcher.exe',
    'DNF60_ACT12/ACT12_Server/a12_compat_vendor.exe',
    'DNF60_ACT12/ACT12_Server/a12_account_editor.exe',
    'DNF60_ACT12/ACT12_Server/login_service_x86/a12_registration_server.exe'
)
if($Windows7Runtime){$taskLegacyUi+='DNF60_ACT12/ACT12_Server/login_service/a12_registration_server.exe'}
foreach($taskFile in $taskLegacyUi){
    $candidate=Join-Path $taskInstall $taskFile
    if(Test-Path -LiteralPath $candidate -PathType Leaf){Remove-Item -LiteralPath $candidate}
}
$taskSources=@('Dnf60Control.cs','GameServerDesktop.cs','ClientExitMonitor.cs','LocalAccountWindow.cs','ControlLocks.cs','LauncherStartupMonitor.cs','LauncherMode.cs','LanguageSupport.cs','LanSession.cs','LanRoomWindow.cs','LanRoomText.cs','GameVolume.cs','GamePlaySettings.cs','GamePreferencesBridge.cs','GamepadInput.cs','SdlGamepad.cs','GameWindow.cs') | ForEach-Object {Join-Path $PSScriptRoot "setup\$_"}
$taskSources+=Join-Path $taskPortable 'RelayPortPreflight.cs'
& $taskCompiler @taskCommon "/out:$taskInstall\AradHomeward.exe" @taskSources $taskProgramPaths
if($LASTEXITCODE-ne 0){throw 'Controller compilation failed.'}
Copy-Item -LiteralPath (Join-Path $taskInstall 'AradHomeward.exe') -Destination (Join-Path $taskInstall 'StopAll.exe')
$taskTrainerSources=Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'trainer\desktop') -File -Filter '*.cs' | ForEach-Object {$_.FullName}
$taskTrainerSources+=Join-Path $PSScriptRoot 'setup\LanRoomText.cs'
$taskTrainerSources+=Join-Path $PSScriptRoot 'setup\GamePlaySettings.cs'
& $taskCompiler @taskCommon "/out:$taskInstall\AradTrainer.exe" @taskTrainerSources $taskProgramPaths
if($LASTEXITCODE-ne 0){throw 'Trainer compilation failed.'}
Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'trainer') -File -Filter '*.py' | Copy-Item -Destination (Join-Path $taskInstall 'trainer')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'trainer\item-grant-rules.json') -Destination (Join-Path $taskInstall 'trainer')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'trainer\merchant-caption-index.json') -Destination (Join-Path $taskInstall 'trainer')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'trainer\market-price-reference.tsv') -Destination (Join-Path $taskInstall 'trainer')
& (Join-Path $taskInstall 'runtime\python\python.exe') -B (Join-Path $taskPortable 'fix_gift_packages.py') $taskInstall --install
if($LASTEXITCODE-ne 0){throw 'ACT12 gift package repair failed.'}
if(!$taskGiftReady){Apply-NativeSettingsFixes}
& $taskCompiler @taskCommon "/out:$taskInstall\CheckStartup.exe" "/resource:$taskPortable\startup_probe.py,startup_probe.py" (Join-Path $taskPortable 'StartupDiagnostics.cs') $taskProgramPaths
if($LASTEXITCODE-ne 0){throw 'Diagnostics compilation failed.'}
if($ClientRuntime){
    Copy-Item -LiteralPath $ClientRuntime -Destination (Join-Path $taskInstall 'DNF60_ACT12\ACT12\a12_live_score.dll')
    & (Join-Path $taskInstall 'runtime\python\python.exe') -I -B (Join-Path $PSScriptRoot 'setup\localization\build_zh_hans_item_repairs.py') $taskInstall
    if($LASTEXITCODE-ne 0){throw 'Simplified Chinese item repair pack build failed.'}
}
$taskManifestPath=Join-Path $taskInstall 'localization\manifest.json'
$taskData=Get-Content -LiteralPath $taskManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if($ClientRuntime){
    $taskPack=Join-Path $taskInstall 'localization\packs\zh-Hans.arlp'
    $taskData.packHashes.'zh-Hans'=(Get-FileHash -LiteralPath $taskPack -Algorithm SHA256).Hash.ToLowerInvariant()
}
foreach($taskFile in (@('阿拉德·归途.exe','备用关闭.exe','归途修改器.exe','DNF60控制台.exe','启动检查.exe','DNF60_ACT12/ACT12/开始游戏.exe') + $taskLegacyUi)){
    $taskData.runtimeHashes.PSObject.Properties.Remove($taskFile)
}
foreach($taskFile in @('AradHomeward.exe','AradTrainer.exe','CheckStartup.exe','StopAll.exe','DNF60_ACT12/ACT12/LegacyLauncher.exe','trainer/lan_room.py','trainer/lan_guest.py','trainer/lan_network.py','trainer/lan_save.py','trainer/account_vault.py','trainer/runtime_compat.py','trainer/login_service.py','trainer/input_scene.py','trainer/item_grants.py','trainer/item-grant-rules.json','trainer/first_run.py','trainer/item_unlock.py')){
    $taskData.runtimeHashes | Add-Member -NotePropertyName $taskFile -NotePropertyValue '' -Force
}
foreach($taskFile in @('runtime/gamepad/SDL2.dll','runtime/gamepad/gamecontrollerdb.txt')){
    $taskData.runtimeHashes | Add-Member -NotePropertyName $taskFile -NotePropertyValue '' -Force
}
foreach($taskFile in @('trainer/save_paths.py','trainer/save_bootstrap.py','trainer/catalog_browse.py','trainer/inventory_repair.py','trainer/market_directory.py','trainer/market_view.py','trainer/market_pricing.py','trainer/market-price-reference.tsv','trainer/town_scene.py','trainer/merchant-caption-index.json','trainer/dungeon_permissions.py','trainer/companion_doors.py','trainer/tower_exit.py')){
    $taskData.runtimeHashes | Add-Member -NotePropertyName $taskFile -NotePropertyValue '' -Force
}
$taskData.runtimeHashes.PSObject.Properties.Remove('localization/sprites/hud-button-rims.img')
foreach($taskPatch in @('manifest.json','hud-button-centering.img','hud-menu-backing.img','minimap-heading.img') + @(0..3 | ForEach-Object {"lorien-floor-$_.img"})){
    $taskData.runtimeHashes | Add-Member -NotePropertyName "localization/sprites/$taskPatch" -NotePropertyValue '' -Force
}
foreach($taskEntry in $taskData.runtimeHashes.PSObject.Properties){
    $taskFile=Join-Path $taskInstall $taskEntry.Name
    if(!(Test-Path -LiteralPath $taskFile)){throw "Missing language component: $($taskEntry.Name)"}
    $taskEntry.Value=(Get-FileHash -LiteralPath $taskFile -Algorithm SHA256).Hash.ToLowerInvariant()
}
[IO.File]::WriteAllText($taskManifestPath,($taskData | ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
& (Join-Path $taskInstall 'runtime\python\python.exe') -B (Join-Path $PSScriptRoot 'setup\localization\repair_text_packs.py') $taskInstall (Join-Path $PSScriptRoot 'setup\localization\item_unlock_text.json')
if($LASTEXITCODE-ne 0){throw 'Item unlock text pack build failed.'}
Write-Output 'Portable Windows programs built and language hashes refreshed.'
