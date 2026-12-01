#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "PDF Studio"
#define AppExeName "PDFStudio.exe"

[Setup]
AppId={{AC44F94B-A835-43B9-884A-B97164166579}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=PDF Studio
DefaultDirName={autopf}\PDF Studio
DefaultGroupName=PDF Studio
UninstallDisplayIcon={app}\{#AppExeName}
SetupIconFile=..\assets\pdf-studio.ico
WizardSmallImageFile=..\assets\pdf-studio-wizard.bmp
WizardSmallImageBackColor=$202124
OutputDir=..\build\installer
OutputBaseFilename=PDFStudio-Setup
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\PDFStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PDF Studio"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\PDF Studio"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch PDF Studio"; Flags: postinstall nowait skipifsilent
