; Inno-Setup-Skript für PDFuchs.
; Aufruf: iscc /DAppVersion=1.3.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
; Dieselbe AppId wie zu Zeiten von „Blatt“: PDFuchs ersetzt eine Blatt-Installation als Update.
AppId={{6B1E5C2A-9F3D-4E8B-A7C1-2D4F8E0B3A91}
AppName=PDFuchs
AppVersion={#AppVersion}
AppPublisher=PDFuchs-Projekt
AppPublisherURL=https://github.com/bspec141/pdfuchs
DefaultDirName={autopf}\PDFuchs
; nicht in den alten Ordner „Blatt“ installieren – der wird im [Code]-Teil aufgeräumt
UsePreviousAppDir=no
UsePreviousGroup=no
DefaultGroupName=PDFuchs
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=Output
OutputBaseFilename=PDFuchs-Setup-{#AppVersion}
SetupIconFile=pdfuchs.ico
UninstallDisplayIcon={app}\PDFuchs.exe
UninstallDisplayName=PDFuchs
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
de.AssocTask=PDFuchs als PDF-Programm registrieren (erscheint unter „Öffnen mit“ und kann als Standard gewählt werden)
en.AssocTask=Register PDFuchs as a PDF application (shows up in "Open with" and can be chosen as default)
de.AssocGroup=Dateizuordnung:
en.AssocGroup=File association:
de.MakeDefault=Jetzt PDFuchs als Standard-App für PDFs festlegen (öffnet die Windows-Einstellungen)
en.MakeDefault=Make PDFuchs the default PDF app now (opens Windows Settings)
de.PdfDoc=PDF-Dokument
en.PdfDoc=PDF document
de.DeleteSettings=Sollen auch deine persönlichen PDFuchs-Einstellungen und eigenen Stempel gelöscht werden?%n%n(Bei „Nein“ bleiben sie für eine spätere Neuinstallation erhalten.)
en.DeleteSettings=Also delete your personal PDFuchs settings and custom stamps?%n%n(Choose "No" to keep them for a later reinstall.)

[Tasks]
Name: "assocpdf"; Description: "{cm:AssocTask}"; GroupDescription: "{cm:AssocGroup}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Reste der Vorgängerversion „Blatt“ (der Programmordner wird im [Code]-Teil entfernt)
Type: filesandordirs; Name: "{autoprograms}\Blatt"
Type: files; Name: "{autodesktop}\Blatt.lnk"
Type: filesandordirs; Name: "{localappdata}\Blatt\updates"
Type: dirifempty; Name: "{localappdata}\Blatt"

[Files]
Source: "..\dist\PDFuchs\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PDFuchs"; Filename: "{app}\PDFuchs.exe"
Name: "{group}\PDFuchs deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PDFuchs"; Filename: "{app}\PDFuchs.exe"; Tasks: desktopicon
; Wer ein Desktop-Symbol für Blatt hatte, bekommt eines für PDFuchs
Name: "{autodesktop}\PDFuchs"; Filename: "{app}\PDFuchs.exe"; Check: HadBlattDesktopIcon

[Registry]
; HKA = HKLM bei Installation für alle Benutzer, sonst HKCU
; ---- Aufräumen: Registrierung unter dem alten Namen „Blatt“
Root: HKA; Subkey: "Software\Classes\Applications\Blatt.exe"; ValueType: none; Flags: deletekey
Root: HKA; Subkey: "Software\Blatt"; ValueType: none; Flags: deletekey
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: none; ValueName: "Blatt"; Flags: deletevalue
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: none; ValueName: "Blatt.PDF"; Flags: deletevalue
; Wer Blatt als Standard-App gewählt hatte, behält seine Wahl: Windows merkt sich die ProgID
; „Blatt.PDF“. Sie bleibt deshalb bestehen und startet jetzt PDFuchs.
Root: HKA; Subkey: "Software\Classes\Blatt.PDF"; ValueType: string; ValueName: ""; ValueData: "{cm:PdfDoc}"; Flags: uninsdeletekey; Check: HadBlattProgId
Root: HKA; Subkey: "Software\Classes\Blatt.PDF"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "{cm:PdfDoc}"; Check: HadBlattProgId
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\PDFuchs.exe"",0"; Check: HadBlattProgId
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "PDFuchs"; Check: HadBlattProgId
Root: HKA; Subkey: "Software\Classes\Blatt.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\PDFuchs.exe"" ""%1"""; Check: HadBlattProgId
; ---- ProgID
Root: HKA; Subkey: "Software\Classes\PDFuchs.PDF"; ValueType: string; ValueName: ""; ValueData: "{cm:PdfDoc}"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\PDFuchs.PDF"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "{cm:PdfDoc}"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\PDFuchs.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\PDFuchs.exe"",0"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\PDFuchs.PDF\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "PDFuchs"; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\PDFuchs.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\PDFuchs.exe"" ""%1"""; Tasks: assocpdf
; In „Öffnen mit“ für .pdf aufnehmen (ohne die bestehende Standard-App zu überschreiben)
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "PDFuchs.PDF"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\PDFuchs.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "PDFuchs"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\PDFuchs.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Tasks: assocpdf
Root: HKA; Subkey: "Software\Classes\Applications\PDFuchs.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\PDFuchs.exe"" ""%1"""; Tasks: assocpdf
; Capabilities: damit PDFuchs in „Standard-Apps“ der Windows-Einstellungen auftaucht
Root: HKA; Subkey: "Software\PDFuchs"; Flags: uninsdeletekey; Tasks: assocpdf
Root: HKA; Subkey: "Software\PDFuchs\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "PDFuchs"; Tasks: assocpdf
Root: HKA; Subkey: "Software\PDFuchs\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Freier PDF-Editor"; Tasks: assocpdf
Root: HKA; Subkey: "Software\PDFuchs\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: """{app}\PDFuchs.exe"",0"; Tasks: assocpdf
Root: HKA; Subkey: "Software\PDFuchs\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "PDFuchs.PDF"; Tasks: assocpdf
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "PDFuchs"; ValueData: "Software\PDFuchs\Capabilities"; Flags: uninsdeletevalue; Tasks: assocpdf

[Run]
Filename: "ms-settings:defaultapps?registeredAppMachine=PDFuchs"; Description: "{cm:MakeDefault}"; Flags: shellexec postinstall skipifsilent nowait; Tasks: assocpdf; Check: IsAdminInstallMode and not HadBlattProgId
Filename: "ms-settings:defaultapps?registeredAppUser=PDFuchs"; Description: "{cm:MakeDefault}"; Flags: shellexec postinstall skipifsilent nowait; Tasks: assocpdf; Check: (not IsAdminInstallMode) and (not HadBlattProgId)
Filename: "{app}\PDFuchs.exe"; Description: "{cm:LaunchProgram,PDFuchs}"; Flags: nowait postinstall skipifsilent
; Nach einem automatischen Update (still, /UPDATE=1) PDFuchs wieder starten
Filename: "{app}\PDFuchs.exe"; Flags: nowait; Check: IsUpdate

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\PDFuchs\updates"
Type: dirifempty; Name: "{localappdata}\PDFuchs"
Type: dirifempty; Name: "{app}"

[Code]
var
  OldStateKnown: Boolean;
  OldProgId: Boolean;
  OldDesktopIcon: Boolean;

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

{ Zustand der Blatt-Installation merken, bevor [InstallDelete] ihn aufräumt. }
procedure RememberOldState;
begin
  if not OldStateKnown then
  begin
    OldProgId := RegKeyExists(HKA, 'Software\Classes\Blatt.PDF');
    OldDesktopIcon := FileExists(ExpandConstant('{autodesktop}\Blatt.lnk'));
    OldStateKnown := True;
  end;
end;

function HadBlattProgId: Boolean;
begin
  RememberOldState;
  Result := OldProgId;
end;

function HadBlattDesktopIcon: Boolean;
begin
  RememberOldState;
  Result := OldDesktopIcon;
end;

{ Alter Programmordner „Blatt“ – nur löschen, wenn dort wirklich Blatt.exe lag. }
procedure RemoveOldBlattDir;
var
  OldDir: String;
  Tries: Integer;
begin
  OldDir := ExpandConstant('{autopf}\Blatt');
  if (CompareText(OldDir, ExpandConstant('{app}')) = 0) or not FileExists(OldDir + '\Blatt.exe') then
    Exit;
  { Beim Auto-Update beendet sich Blatt gerade selbst – kurz warten, bis die EXE frei ist. }
  Tries := 0;
  while FileExists(OldDir + '\Blatt.exe') and not DeleteFile(OldDir + '\Blatt.exe') and (Tries < 20) do
  begin
    Sleep(500);
    Tries := Tries + 1;
  end;
  DelTree(OldDir, True, True, True);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    RememberOldState;
    RemoveOldBlattDir;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dir: String;
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
  begin
    Dir := ExpandConstant('{userappdata}\PDFuchs');
    if DirExists(Dir) then
      if MsgBox(ExpandConstant('{cm:DeleteSettings}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Dir, True, True, True);
  end;
end;
