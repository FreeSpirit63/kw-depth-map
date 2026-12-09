# KWDepthmapStudio - Creator and owner: Arthur Robert Schmitt.
param([Parameter(Mandatory)][string] $Installer)

$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Installer
$version = $file.VersionInfo.FileVersion.Trim()
if ($version -cnotmatch '^\d{1,3}(?:\.\d{1,3}){1,2}[a-z]?$' -or $file.Name -cne "KWDepthmapStudio-v$version-Setup.exe") {
    throw 'The installer filename and version metadata must match.'
}
$data = [ordered]@{
    product = 'KWDepthmapStudio'
    version = $version
    installer = $file.Name
    size = $file.Length
    sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
}
$source = Join-Path $file.DirectoryName 'update.json'
$temporary = "$source.$([guid]::NewGuid().ToString('N')).tmp"
try {
    [IO.File]::WriteAllText($temporary, ($data | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    if ([IO.File]::Exists($source)) {
        [IO.File]::Replace($temporary, $source, [NullString]::Value)
    } else {
        [IO.File]::Move($temporary, $source)
    }
} finally {
    if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
}
