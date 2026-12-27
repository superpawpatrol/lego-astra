#define Name "Astra"
[Setup]
AppId=Astra.LEGO.Desktop
AppName=Astra
AppVersion={#Version}
AppPublisher=Astra
AppPublisherURL=https://github.com/superpawpatrol/lego-astra
AppUpdatesURL=https://github.com/superpawpatrol/lego-astra/releases
DefaultDirName={localappdata}\Programs\Astra
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
UninstallDisplayIcon={app}\Astra.exe
SetupIconFile=..\build\Astra.ico
OutputDir=..\dist
OutputBaseFilename=Astra-{#Version}-Windows-x64
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#Version}.0

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: desktopicon; Description: "Créer un raccourci sur le Bureau"; Flags: unchecked

[Files]
Source: "..\dist\Astra\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Astra"; Filename: "{app}\Astra.exe"
Name: "{autodesktop}\Astra"; Filename: "{app}\Astra.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Astra.exe"; Description: "Lancer Astra"; Flags: nowait postinstall skipifsilent
