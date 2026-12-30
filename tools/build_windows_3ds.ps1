# Build only trusted open-source toolchains. No game input, assets or game-derived output.
# Run from a Visual Studio 2022 x64 Developer PowerShell with Git, Rust,
# CMake >=3.25, Ninja, Python and LLVM clang/clang-cl on PATH.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Workspace,
    [Parameter(Mandatory=$true)][string]$DawnPrefix,
    [Parameter(Mandatory=$true)][string]$SDL3Dir
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$work = [IO.Path]::GetFullPath($Workspace)
if ($work.TrimEnd('\') -ieq $root.TrimEnd('\') -or $work.StartsWith($root.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)) {
    throw 'The upstream workspace must be outside DualScreenNative.'
}
# Resolve existing package roots before starting any build.
$DawnPrefix = (Resolve-Path $DawnPrefix).Path
$SDL3Dir = (Resolve-Path $SDL3Dir).Path
foreach ($tool in @('git','cargo','cmake','ninja','clang','clang-cl','python')) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Missing required tool: $tool" }
}
function Run([string]$Program,[string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with $LASTEXITCODE" }
}
function Checkout([string]$Name,[string]$Url,[string]$Revision) {
    $dest = Join-Path $work $Name
    if (-not (Test-Path $dest)) {
        Run 'git' @('clone','--no-checkout',$Url,$dest)
        Run 'git' @('-C',$dest,'checkout','--detach',$Revision)
    }
    $actual = (& git -C $dest rev-parse HEAD)
    if ($LASTEXITCODE -ne 0 -or $actual.Trim() -ne $Revision) { throw "Revision mismatch in $dest; use a clean dedicated checkout." }
    $dirty = (& git -C $dest status --porcelain --untracked-files=no)
    if ($LASTEXITCODE -ne 0 -or $dirty) { throw "Tracked changes in $dest; refusing to build." }
}
New-Item -ItemType Directory -Force -Path $work | Out-Null
Checkout '3dsrecomp' 'https://github.com/zeranemesis/3dsrecomp.git' 'f12caa7361279225a78737e27f88e6dc3e505d1e'
Checkout 'ctrnative' 'https://github.com/zeranemesis/ctrnative.git' 'd6b0851c7017493b4139fcfd7fa0f98da4c9349e'
Checkout 'picanative' 'https://github.com/zeranemesis/picanative.git' 'c6b31963f88fdfebd15327ce8db1508b70850202'
$recomp = Join-Path $work '3dsrecomp'
$ctr = Join-Path $work 'ctrnative'
$pica = Join-Path $work 'picanative'
Run 'cargo' @('build','--manifest-path',(Join-Path $recomp 'Cargo.toml'),'--release','--locked')
# The pinned CTRNative CMake file expects PicaNative's build/Release DLL layout.
Run 'cmake' @('-S',$pica,'-B',(Join-Path $pica 'build'),'-G','Visual Studio 17 2022','-A','x64',"-DCMAKE_PREFIX_PATH=$DawnPrefix","-DSDL3_DIR=$SDL3Dir",'-DPICANATIVE_TOOLS=OFF')
Run 'cmake' @('--build',(Join-Path $pica 'build'),'--config','Release')
Run 'cmake' @('-S',$ctr,'-B',(Join-Path $ctr 'build'),'-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_C_COMPILER=clang-cl','-DCMAKE_CXX_COMPILER=clang-cl',"-DRECOMP_DIR=$(Join-Path $recomp 'abi')","-DPICANATIVE_DIR=$pica")
Run 'cmake' @('--build',(Join-Path $ctr 'build'),'--config','Release')
$hostExe = Join-Path $ctr 'build\ctrnative.exe'
if (-not (Test-Path $hostExe)) { throw 'Host build output missing.' }
Push-Location $root
try {
    Run 'python' @('-m','tools.probe_pica3ds','--library',(Join-Path $ctr 'build\picanative_engine.dll'),'--output',(Join-Path $work ("pica-probe-"+[DateTime]::UtcNow.ToString("yyyyMMddHHmmss")+".ppm")))
} finally {
    Pop-Location
}
Write-Host "External toolchain and offscreen synthetic graphics probe completed. Host: $hostExe"
Write-Host 'No commercial game has been executed.'
