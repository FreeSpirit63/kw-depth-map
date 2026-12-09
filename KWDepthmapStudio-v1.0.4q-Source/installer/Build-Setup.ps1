# KWDepthmapStudio - Creator and owner: Arthur Robert Schmitt.
param(
    [Parameter(Mandatory)][string] $Compiler,
    [Parameter(Mandatory)][string] $BuildDirectory,
    [string] $CpuWheel,
    [switch] $StageOnly,
    [ValidatePattern('^https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/?$')]
    [string] $GitHubRepo
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot
$build = (New-Item -ItemType Directory -Force $BuildDirectory).FullName
$stage = Join-Path $build ('stage-' + [guid]::NewGuid().ToString('N'))
$runtime = Join-Path $stage 'runtime'
$model = Join-Path $stage 'model'
$redist = Join-Path $stage 'vc_redist.x64.exe'
$base = py -3.12 -c "import sys; assert sys.maxsize > 2**32; print(sys.base_prefix)"
if ($LASTEXITCODE -ne 0) { throw '64-bit Python 3.12 is required to build the installer.' }

robocopy $base $runtime /E /XD Doc include libs Scripts site-packages __pycache__ test tests /NFL /NDL /NJH /NJS
if ($LASTEXITCODE -ge 8) { throw 'Could not stage the Python runtime.' }
$python = Join-Path $runtime 'python.exe'
& $python -I -m ensurepip --default-pip
if ($LASTEXITCODE -ne 0) { throw 'Could not stage pip.' }
if ($CpuWheel) {
    & $python -I -m pip --isolated install --no-deps $CpuWheel
} else {
    & $python -I -m pip --isolated install --no-deps 'torch==2.8.0+cpu' --index-url https://download.pytorch.org/whl/cpu
}
if ($LASTEXITCODE -ne 0) { throw 'Could not stage CPU PyTorch.' }
& $python -I -m pip --isolated install -r (Join-Path $project 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not stage application dependencies.' }

New-Item -ItemType Directory -Path $model | Out-Null
@'
from pathlib import Path
from shutil import copy2
import sys
from huggingface_hub import hf_hub_download

target = Path(sys.argv[1])
repo = "depth-anything/Depth-Anything-V2-Small-hf"
revision = "5426e4f0f36572d16453bbda7a8389317b1bef99"
for name in ("config.json", "preprocessor_config.json", "model.safetensors", "README.md"):
    copy2(hf_hub_download(repo, name, revision=revision), target / name)
'@ | & $python -I - $model
if ($LASTEXITCODE -ne 0) { throw 'Could not bundle the model.' }
$foreground = Join-Path $model 'isnet-general-use.onnx'
$localForeground = Join-Path $project 'model\isnet-general-use.onnx'
if (Test-Path -LiteralPath $localForeground) {
    Copy-Item -LiteralPath $localForeground -Destination $foreground
} else {
    curl.exe --fail --location --silent --show-error 'https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx' --output $foreground
    if ($LASTEXITCODE -ne 0) { throw 'Could not bundle the background-removal model.' }
}
if ((Get-FileHash -LiteralPath $foreground -Algorithm SHA256).Hash -ne '60920E99C45464F2BA57BEE2AD08C919A52BBF852739E96947FBB4358C0D964A') {
    throw 'Invalid background-removal checkpoint.'
}
curl.exe --fail --location --silent --show-error 'https://www.apache.org/licenses/LICENSE-2.0.txt' --output (Join-Path $model 'LICENSE.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not bundle the model license.' }
$da3 = Join-Path $model 'da3-small\onnx'
New-Item -ItemType Directory -Force $da3 | Out-Null
$revision = '0b6a7f3bf5595f9950b91389e0da3a0de130324c'
$da3Files = @{
    'model.onnx' = '396008798244a074297fd88e450433b1357fc687f534939375c804ded86e7b2a'
    'model.onnx_data' = '802bb24741e67f5bb2b369fc64d40afe11439cc895d676d658d65cfb75c9860f'
}
foreach ($name in $da3Files.Keys) {
    $asset = Join-Path $da3 $name
    curl.exe --fail --location --silent --show-error "https://huggingface.co/onnx-community/depth-anything-v3-small/resolve/$revision/onnx/$name" --output $asset
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ne $da3Files[$name]) {
        throw "Invalid Depth Anything 3 checkpoint file: $name"
    }
}
curl.exe --fail --location --silent --show-error 'https://aka.ms/vc14/vc_redist.x64.exe' --output $redist
if ($LASTEXITCODE -ne 0) { throw 'Could not download the Microsoft Visual C++ runtime.' }
$signature = Get-AuthenticodeSignature $redist
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Microsoft Corporation,') {
    throw 'The Microsoft Visual C++ runtime did not have a valid Microsoft signature.'
}

$stage
if ($StageOnly) { return }
$compilerLicense = Join-Path (Split-Path (Get-Item -LiteralPath $Compiler).FullName) 'license.txt'
& $python -I (Join-Path $PSScriptRoot 'Collect-Notices.py') $compilerLicense (Join-Path $stage 'licenses')
if ($LASTEXITCODE -ne 0) { throw 'Could not collect runtime and installer notices.' }
$output = Join-Path $project 'dist'
$compilerArgs = @("/DStage=$stage", "/O$output")
if ($GitHubRepo) { $compilerArgs += "/DUpdateSource=$GitHubRepo" }
& $Compiler @compilerArgs (Join-Path $PSScriptRoot 'DepthMapStudio.iss')
if ($LASTEXITCODE -ne 0) { throw "Installer build failed. Staged files are in $stage" }
$version = & $python -EsB -c "import sys; sys.path.insert(0, sys.argv[1]); from depth_output import APP_VERSION; print(APP_VERSION)" $project
if ($LASTEXITCODE -ne 0) { throw 'Could not read application version.' }
& (Join-Path $PSScriptRoot 'Publish-Update.ps1') -Installer (Join-Path $output "KWDepthmapStudio-v$version-Setup.exe")
