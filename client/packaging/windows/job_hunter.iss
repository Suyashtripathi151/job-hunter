; Inno Setup script for Job Hunter (Windows installer).
;
; Build with Inno Setup (ISCC.exe), AFTER PyInstaller has produced
; dist\JobHunter\:
;   pyinstaller job_hunter.spec --noconfirm
;   iscc packaging\windows\job_hunter.iss
;
; Produces: packaging\windows\output\JobHunterSetup-<version>.exe
;
; Installs per-user (no admin rights required) into
; %LOCALAPPDATA%\Programs\JobHunter - this matches the app's own
; per-user data directory scheme (config/config_manager.py), so both
; the program files and its data live under the same user profile.

#define MyAppName "Job Hunter"
#define MyAppVersion GetEnv("JOBHUNTER_VERSION")
#if MyAppVersion == ""
  #define MyAppVersion "2.0.0"
#endif
#define MyAppPublisher "Job Hunter"
#define MyAppExeName "JobHunter.exe"
#define SourceDir "..\..\dist\JobHunter"

[Setup]
AppId={{B6F6E9C1-6D64-4E7B-9B6E-6B6C5B9C9A11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; No admin/UAC prompt - installs entirely within the user's own profile.
PrivilegesRequired=lowest
OutputDir=output
OutputBaseFilename=JobHunterSetup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

; Uninstalling removes the installed program files. Persistent user data
; (config, DB, saved browser session, logs) lives under
; %LOCALAPPDATA%\JobHunter (separate from the install dir) and is
; deliberately left in place - matches normal Windows app conventions
; and means a reinstall doesn't lose the user's profile/history.
