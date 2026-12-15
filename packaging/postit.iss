; Windows-telepítő (Inno Setup 6) a PyInstallerrel épített dist\Post-it mappából.
; Építés (a tároló gyökeréből, a PyInstaller után):
;   iscc /DAppVersion=10 packaging\postit.iss      -> dist\Post-it-setup.exe
; Rendszergazdai jog nélkül, a felhasználó saját mappájába telepít. A cetlik és a beállítások
; az %APPDATA%\Post-it mappában vannak: eltávolításkor megmaradnak.

#ifndef AppVersion
  #define AppVersion "0"
#endif

[Setup]
AppId={{6C1E8F0A-3D2B-4E57-9A61-5F0B2C7D9E14}
AppName=Post-it
AppVersion=1.{#AppVersion}
AppVerName=Post-it 1.{#AppVersion}
AppPublisher=Post-it
DefaultDirName={localappdata}\Programs\Post-it
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Post-it-setup
SetupIconFile=..\build\postit.ico
UninstallDisplayIcon={app}\Post-it.exe
UninstallDisplayName=Post-it
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "hu"; MessagesFile: "compiler:Languages\Hungarian.isl"

[Tasks]
Name: "autostart"; Description: "Indítás a Windowsszal"; GroupDescription: "Egyebek:"
Name: "desktopicon"; Description: "Parancsikon az asztalon"; GroupDescription: "Egyebek:"; Flags: unchecked

[Files]
Source: "..\dist\Post-it\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; régi verzió maradékai (a PyInstaller-mappa tartalma verziónként változhat)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\Post-it"; Filename: "{app}\Post-it.exe"
Name: "{userdesktop}\Post-it"; Filename: "{app}\Post-it.exe"; Tasks: desktopicon

[Registry]
; ugyanaz a bejegyzés, amit a program „Indítás a Windowsszal” kapcsolója kezel
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PostIt"; ValueData: """{app}\Post-it.exe"" --no-browser"; Tasks: autostart

[Run]
Filename: "{app}\Post-it.exe"; Description: "Post-it indítása"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im Post-it.exe"; Flags: runhidden; RunOnceId: "StopPostit"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Value: string;
begin
  { az automatikus indítást csak akkor töröljük, ha erre a telepítésre mutat }
  if CurUninstallStep = usPostUninstall then
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'PostIt', Value) then
      if Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Value)) > 0 then
        RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'PostIt');
end;
