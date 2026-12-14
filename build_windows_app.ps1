$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspace = Split-Path -Parent $repo
$buildRoot = Join-Path $workspace "build_windows_app"
$distRoot = Join-Path $workspace "Reclamos_Hidricos_Windows"
$pyinstallerDist = Join-Path $buildRoot "dist"
$pyinstallerWork = Join-Path $buildRoot "work"
$specRoot = Join-Path $buildRoot "spec"

foreach ($path in @($buildRoot, $distRoot)) {
    if (Test-Path -LiteralPath $path) {
        $resolved = (Resolve-Path -LiteralPath $path).Path
        if (-not $resolved.StartsWith((Resolve-Path -LiteralPath $workspace).Path, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Ruta de limpieza fuera del workspace: $resolved"
        }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}

New-Item -ItemType Directory -Force -Path $buildRoot, $distRoot, $specRoot | Out-Null

python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name ReclamosHidricos `
    --paths (Join-Path $repo "src") `
    --distpath $pyinstallerDist `
    --workpath $pyinstallerWork `
    --specpath $specRoot `
    --collect-all sklearn `
    --collect-all scipy `
    (Join-Path $repo "src\windows_launcher.py")

$appSource = Join-Path $pyinstallerDist "ReclamosHidricos"
if (-not (Test-Path -LiteralPath (Join-Path $appSource "ReclamosHidricos.exe"))) {
    throw "PyInstaller no genero ReclamosHidricos.exe"
}

Copy-Item -Path (Join-Path $appSource "*") -Destination $distRoot -Recurse -Force
Copy-Item -LiteralPath (Join-Path $workspace "outputs") -Destination (Join-Path $distRoot "datos") -Recurse -Force

@'
{
  "data_dir": "datos",
  "host": "127.0.0.1",
  "port": 18765
}
'@ | Set-Content -LiteralPath (Join-Path $distRoot "config.json") -Encoding UTF8

@'
RECLAMOS HIDRICOS - APLICACION PORTABLE PARA WINDOWS

1. Mantenga todos los archivos dentro de esta carpeta.
2. Ejecute ReclamosHidricos.exe.
3. La aplicacion iniciara el servidor local y abrira la pagina principal.
4. Para finalizar correctamente, use "Cerrar aplicacion" en la ventana.

CARPETA DATOS
Todos los CSV, KMZ, HTML y archivos del modelo se encuentran en "datos".
Puede respaldar esa carpeta o configurar en config.json una ruta absoluta
sincronizada con Google Drive Desktop.

No es necesario instalar Python.
Se necesita conexion a Internet para cargar los mapas y consultar geolocalizaciones.
'@ | Set-Content -LiteralPath (Join-Path $distRoot "LEEME.txt") -Encoding UTF8

$zipPath = Join-Path $workspace "Reclamos_Hidricos_Windows.zip"
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -Path (Join-Path $distRoot "*") -DestinationPath $zipPath -Force

Get-Item -LiteralPath (Join-Path $distRoot "ReclamosHidricos.exe"), $zipPath |
    Select-Object FullName, Length, LastWriteTime
