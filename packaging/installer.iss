; Inno-Setup-Skript für Blatt.
; Aufruf: iscc /DAppVersion=1.1.0 packaging\installer.iss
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
; Windows über geänderte Dateizuordnungen informieren
ChangesAssociations=yes
CloseApplications=yes

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.AssocTask=Blatt als PDF-Programm registrieren (erscheint unter „Öffnen mit“ und kann als Standard gewählt werden)
en.AssocTask=Register Blatt as a PDF application (shows up in "Open with" and can be chosen as default)
de.AssocGroup=Dateizuordnung:
en.AssocGroup=File association:
de.MakeDefault=Jetzt Blatt als Standard-App für PDFs festlegen (öffnet die Windows-Einstellungen)
en.MakeDefault=Make Blatt the default PDF app now (opens Windows Settings)
de.PdfDoc=PDF-Dokument
en.PdfDoc=PDF document
de.DeleteSettings=Sollen auch deine persönlichen Blatt-Einstellungen und eigenen Stempel gelöscht werden?%n%n(Bei „Nein“ bleiben sie für eine spätere Neuinstallation erhalten.)
en.DeleteSettings=Also delete your personal Blatt settings and custom stamps?%n%n(Choose "No" to keep them for a later reinstall.)

[Tasks]
Name: "assocpdf"; Description: "{cm:AssocTask}"; GroupDescription: "{cm:AssocGroup}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Blatt\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Blatt"; Filename: "{app}\Blatt.exe"
Name: "{group}\Blatt deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Blatt"; Filename: "{app}\Blatt.exe"; Tasks: desktopicon

[Registry]
; HKA = HKLM bei Installation für alle Benutzer, sonst HKCU
; ProgID
Root: HKA; Subkey: "Software\Classes\Blatt.PDF"; ValueType: string; ValueName: ""; ValueData: "{cm:PdfDoc}"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Blatt.PDF"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "{cm:PdfDoc}"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\Blatt.exe"",0"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Blatt"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Blatt.exe"" ""%1"""; Tasks: assocpdf
; In „Öffnen mit“ für .pdf aufnehmen (ohne die bestehende Standard-App zu überschreiben)
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "Blatt.PDF"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\Blatt.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Blatt"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\Blatt.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\Blatt.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Blatt.exe"" ""%1"""; Tasks: assocpdf
; Capabilities: damit Blatt in „Standard-Apps“ der Windows-Einstellungen auftaucht
Root: HKA; Subkey: "Software\Blatt"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\Blatt\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Blatt"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Blatt\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Freier PDF-Editor"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Blatt\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: """{app}\Blatt.exe"",0"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Blatt\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "Blatt.PDF"; Tasks: assocpdf
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Blatt"; ValueData: "Software\Blatt\Capabilities"; Flags: uninsdeletevalue; Tasks: assocpdf

[Run]
Filename: "ms-settings:defaultapps?registeredAppMachine=Blatt"; Description: "{cm:MakeDefault}"; Flags: shellexec postinstall skipifsilent nowait; Tasks: assocpdf; Check: IsAdminInstallMode
Filename: "ms-settings:defaultapps?registeredAppUser=Blatt"; Description: "{cm:MakeDefault}"; Flags: shellexec postinstall skipifsilent nowait; Tasks: assocpdf; Check: not IsAdminInstallMode
Filename: "{app}\Blatt.exe"; Description: "{cm:LaunchProgram,Blatt}"; Flags: nowait postinstall skipifsilent
; Nach einem automatischen Update (still, /UPDATE=1) Blatt wieder starten
Filename: "{app}\Blatt.exe"; Flags: nowait; Check: IsUpdate

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Blatt\updates"
Type: dirifempty; Name: "{localappdata}\Blatt"
Type: dirifempty; Name: "{app}"

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dir: String;
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
  begin
    Dir := ExpandConstant('{userappdata}\Blatt');
    if DirExists(Dir) then
      if MsgBox(ExpandConstant('{cm:DeleteSettings}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Dir, True, True, True);
  end;
end;
