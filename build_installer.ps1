$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspace = Split-Path -Parent $repo
$iss = Join-Path $repo "installer\ReclamosHidricos.iss"
$portableExe = Join-Path $workspace "Reclamos_Hidricos_Windows\ReclamosHidricos.exe"
$portableData = Join-Path $workspace "Reclamos_Hidricos_Windows\datos\index.html"

if (-not (Test-Path -LiteralPath $portableExe)) {
    throw "Falta la aplicacion portable: $portableExe"
}
if (-not (Test-Path -LiteralPath $portableData)) {
    throw "Faltan los datos de la aplicacion: $portableData"
}

$candidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$iscc = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "No se encontro Inno Setup 6. Instalar con: winget install JRSoftware.InnoSetup"
}

cmd /c "subst R: /D >nul 2>&1"
subst R: $workspace
try {
    & $iscc "/DSourceRoot=R:\Reclamos_Hidricos_Windows" "/DInstallerOutput=R:\Instalador_Reclamos_Hidricos" $iss
    if ($LASTEXITCODE -ne 0) {
        throw "La compilacion del instalador fallo con codigo $LASTEXITCODE"
    }
} finally {
    cmd /c "subst R: /D >nul 2>&1"
}

$installer = Join-Path $workspace "Instalador_Reclamos_Hidricos\Instalar_Reclamos_Hidricos.exe"
if (-not (Test-Path -LiteralPath $installer)) {
    throw "No se genero el instalador esperado: $installer"
}

Get-Item -LiteralPath $installer | Select-Object FullName, Length, LastWriteTime
