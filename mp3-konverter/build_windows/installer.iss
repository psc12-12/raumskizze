; Inno-Setup-Skript: erzeugt dist\MP3-Konverter-Setup.exe aus dist\MP3-Konverter\
; Installiert ohne Administratorrechte in den Benutzerordner.
#define AppVer "1.2.0"

[Setup]
AppId={{8C1F7E52-3B9A-4C61-9E1D-6A2F0B7C4D11}
AppName=MP3-Konverter
AppVersion={#AppVer}
AppVerName=MP3-Konverter {#AppVer}
AppPublisher=MP3-Konverter (Open Source)
AppPublisherURL=https://github.com/psc12-12/raumskizze
DefaultDirName={localappdata}\Programs\MP3-Konverter
DefaultGroupName=MP3-Konverter
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MP3-Konverter-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\MP3-Konverter.exe
UninstallDisplayName=MP3-Konverter
VersionInfoVersion={#AppVer}
VersionInfoDescription=MP3-Konverter Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\MP3-Konverter\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\MP3-Konverter"; Filename: "{app}\MP3-Konverter.exe"
Name: "{autodesktop}\MP3-Konverter"; Filename: "{app}\MP3-Konverter.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MP3-Konverter.exe"; Description: "{cm:LaunchProgram,MP3-Konverter}"; Flags: nowait postinstall skipifsilent
