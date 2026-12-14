#define MyAppName "Reclamos Hidricos"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Reclamos Hidricos"
#define MyAppExeName "ReclamosHidricos.exe"
#ifndef SourceRoot
  #define SourceRoot "..\..\Reclamos_Hidricos_Windows"
#endif
#ifndef InstallerOutput
  #define InstallerOutput "..\..\Instalador_Reclamos_Hidricos"
#endif

[Setup]
AppId={{7BFA2A87-AB09-4C4D-B083-A65A6B2298DA}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\Reclamos Hidricos
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#InstallerOutput}
OutputBaseFilename=Instalar_Reclamos_Hidricos
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupLogging=yes
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Dirs]
Name: "{app}\logs"

[Files]
Source: "{#SourceRoot}\ReclamosHidricos.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceRoot}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceRoot}\LEEME.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceRoot}\config.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "{#SourceRoot}\datos\*"; DestDir: "{app}\datos"; Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir {#MyAppName}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\logs"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    MsgBox(
      'La carpeta de datos se conservo en:' + #13#10 +
      ExpandConstant('{app}\datos') + #13#10#13#10 +
      'Puede borrarla manualmente cuando ya no necesite los CSV, KMZ y correcciones.',
      mbInformation,
      MB_OK
    );
end;
