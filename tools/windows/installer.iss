; Installer of the Windows application. See build.bat.
; Installs for the current user only, so Windows asks for no administrator.
#define Root "..\.."
#define Version GetVersionNumbersString(Root + "\dist\FPV Cut\FPV Cut.exe")
#define Short Copy(Version, 1, RPos(".", Version) - 1)

[Setup]
AppId={{6E1B6B0E-5D0C-4D59-9B0E-2B7A0B2C9F21}
AppName=FPV Cut
AppVersion={#Short}
AppVerName=FPV Cut {#Short}
AppPublisher=Far0w
AppPublisherURL=https://github.com/Far0w/FPV_Cut
VersionInfoVersion={#Version}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\FPV Cut
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
ChangesAssociations=yes
AppMutex=FPVCut-running
WizardStyle=modern
SetupIconFile={#Root}\assets\FPV-Cut.ico
UninstallDisplayIcon={app}\FPV Cut.exe
Compression=lzma2/max
SolidCompression=yes
OutputDir={#Root}\dist
OutputBaseFilename=FPV-Cut-Setup-{#StringChange(Short, ".", "-")}

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
en.Project=FPV Cut project
fr.Project=Projet FPV Cut

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Files of an earlier version must not mix with these.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Root}\dist\FPV Cut\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\FPV Cut"; Filename: "{app}\FPV Cut.exe"
Name: "{autodesktop}\FPV Cut"; Filename: "{app}\FPV Cut.exe"; Tasks: desktopicon

[Registry]
; Same names as fpvcut/windows_files.py, so this replaces that registration.
Root: HKA; Subkey: "Software\Classes\.fpv"; ValueType: string; ValueData: "FPVCut.Project"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.fpv\OpenWithProgids"; ValueType: string; ValueName: "FPVCut.Project"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\FPVCut.Project"; ValueType: string; ValueData: "{cm:Project}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\FPVCut.Project\DefaultIcon"; ValueType: string; ValueData: """{app}\FPV Cut.exe"",0"
Root: HKA; Subkey: "Software\Classes\FPVCut.Project\shell\open\command"; ValueType: string; ValueData: """{app}\FPV Cut.exe"" ""%1"""

[Run]
Filename: "{app}\FPV Cut.exe"; Description: "{cm:LaunchProgram,FPV Cut}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Window profile and log only. Projects, tags and styles stay.
Type: filesandordirs; Name: "{localappdata}\FPV Cut"
