; Inno Setup recipe for the Windows installer. Needs dist\Parts Drawer from PyInstaller first.
; ISCC /DVersion=1.2.0 packaging\installer.iss
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppId={{6E0B5C1E-7C0F-4C6E-9B7A-2F6B8F0B8137}
AppName=Parts Drawer
AppVersion={#Version}
AppPublisher=Parts Drawer contributors
AppPublisherURL=https://github.com/g0urav2410/parts-drawer
DefaultDirName={autopf}\Parts Drawer
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
SetupIconFile=..\app\web\icon.ico
UninstallDisplayIcon={app}\Parts Drawer.exe
OutputDir=..\dist
OutputBaseFilename=Parts-Drawer-{#Version}-setup
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Tasks]
Name: desktop; Description: "Put a shortcut on the desktop"

[Files]
Source: "..\dist\Parts Drawer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Parts Drawer"; Filename: "{app}\Parts Drawer.exe"
Name: "{autodesktop}\Parts Drawer"; Filename: "{app}\Parts Drawer.exe"; Tasks: desktop

[Run]
Filename: "{app}\Parts Drawer.exe"; Description: "Open Parts Drawer"; Flags: nowait postinstall skipifsilent

; The inventory lives in the person's own folder and is never touched here, not even on uninstall.
