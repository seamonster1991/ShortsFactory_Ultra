#define MyAppName "ShortsFactory Ultra"
#define MyAppVersion "1.5"
#define MyAppPublisher "ShortsFactory Team"
#define MyAppURL "https://github.com/shortsfactory"
#define MyAppExeName "ShortsFactory.exe"

[Setup]
; NOTE: The value of AppId uniquely identifies this application. Do not use the same AppId value in installers for other applications.
; (To generate a new GUID, click Tools | Generate GUID inside the IDE.)
AppId={{2A89B7E3-5F1D-4C9A-8E2B-1A3D4E5F6G7H}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
;AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
; Remove the following line to run in administrative install mode (install for all users.)
PrivilegesRequired=admin
OutputDir=Output
OutputBaseFilename=ShortsFactory_Setup
SetupIconFile=app_icon.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The main executable from dist folder
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; Include the User Manual
Source: "USER_MANUAL.md"; DestDir: "{app}"; Flags: isreadme
; Include Assets and Images (recursively)
Source: "img\*"; DestDir: "{app}\img"; Flags: ignoreversion recursesubdirs createallsubdirs
; Include Configuration Template (rename to target if not exists? No, just copy as template)
Source: "channels.json"; DestDir: "{app}"; DestName: "channels_template.json"; Flags: ignoreversion
; Include Icon
Source: "app_icon.ico"; DestDir: "{app}"; Flags: ignoreversion
; Include Example env
Source: ".env.example"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\app_icon.ico"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
// Optional: Check if .env exists, if not, copy .env.example to .env?
// For now, let's keep it simple as per manual.
