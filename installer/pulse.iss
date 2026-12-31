; Inno Setup script for the Pulse installer.
; Build: ISCC.exe /DAppVersion=0.4.0 installer\pulse.iss   (expects pulse.exe and vcruntime140.dll in the repo root)
#ifndef AppVersion
  #error Pass the version with /DAppVersion=X.Y.Z
#endif

[Setup]
; Never change AppId: Windows uses it to recognize upgrades.
AppId={{7B0E6C52-3C0B-4E0E-9C1D-5A7E2F4D8B16}
AppName=Pulse
AppVersion={#AppVersion}
AppVerName=Pulse {#AppVersion}
AppPublisher=Pulse
AppPublisherURL=https://github.com/ahmedadel1020/pulse
AppSupportURL=https://github.com/ahmedadel1020/pulse/issues
AppUpdatesURL=https://github.com/ahmedadel1020/pulse/releases
VersionInfoVersion={#AppVersion}
; Per-user install, so no administrator prompt.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Pulse
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SourceDir=..
OutputDir=dist
OutputBaseFilename=pulse-v{#AppVersion}-setup
SetupIconFile=installer\pulse.ico
UninstallDisplayIcon={app}\pulse.exe
UninstallDisplayName=Pulse
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "pulse.exe"; DestDir: "{app}"; Flags: ignoreversion
; Not part of Windows, so ship it beside the app.
Source: "vcruntime140.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "installer\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Pulse"; Filename: "{app}\pulse.exe"
Name: "{userdesktop}\Pulse"; Filename: "{app}\pulse.exe"; Tasks: desktopicon

[Registry]
; Lists Pulse under "Open with" without taking over any file type.
Root: HKCU; Subkey: "Software\Classes\Applications\pulse.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Pulse"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Applications\pulse.exe\shell\open\command"; ValueType: string; ValueData: """{app}\pulse.exe"" ""%1"""

[Run]
Filename: "{app}\pulse.exe"; Description: "{cm:LaunchProgram,Pulse}"; Flags: nowait postinstall skipifsilent
; Pulse passes /RELAUNCH=1 when the user chose to restart for an update.
Filename: "{app}\pulse.exe"; Flags: nowait; Check: WantsRelaunch

[Code]
function WantsRelaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;
