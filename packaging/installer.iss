; Inno-Setup-Skript für Blatt.
; Aufruf: iscc /DAppVersion=1.0.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B1E5C2A-9F3D-4E8B-A7C1-2D4F8E0B3A91}
AppName=Blatt
AppVersion={#AppVersion}
AppPublisher=Blatt-Projekt
AppPublisherURL=https://github.com/bspec141/blatt
DefaultDirName={autopf}\Blatt
DefaultGroupName=Blatt
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=Output
OutputBaseFilename=Blatt-Setup-{#AppVersion}
SetupIconFile=blatt.ico
UninstallDisplayIcon={app}\Blatt.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Blatt\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Blatt"; Filename: "{app}\Blatt.exe"
Name: "{group}\Blatt deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Blatt"; Filename: "{app}\Blatt.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Blatt.exe"; Description: "{cm:LaunchProgram,Blatt}"; Flags: nowait postinstall skipifsilent
