; Inno Setup 6 script of dist\NightExpress-<version>-setup.exe; run through scripts/build_windows_app.ps1,
; which passes /DAppVersion=0.1.0b0 /DNumericVersion=0.1.0 and builds dist\NightExpress\ first.
#ifndef AppVersion
  #error Pass /DAppVersion=<version> (scripts/build_windows_app.ps1 does)
#endif
#ifndef NumericVersion
  #define NumericVersion "0.0.0"
#endif

[Setup]
; Never change AppId: it ties upgrades and the uninstaller to earlier installs.
AppId={{052FDC24-39FB-4CE9-BE71-2814795890AA}
AppName=NightExpress
AppVersion={#AppVersion}
AppPublisher=voloshchukvv
AppPublisherURL=https://github.com/voloshchukvv/NightExpress
AppSupportURL=https://github.com/voloshchukvv/NightExpress/issues
; Paths below are relative to the repository.
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=NightExpress-{#AppVersion}-setup
SetupIconFile=build\windows\NightExpress.ico
; Per-user install into %LOCALAPPDATA%\Programs without admin rights; the user may pick all users.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\NightExpress
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Qt 6: Windows 10 1809 or later.
MinVersion=10.0.17763
UninstallDisplayIcon={app}\NightExpress.exe
UninstallDisplayName=NightExpress
VersionInfoVersion={#NumericVersion}
VersionInfoProductTextVersion={#AppVersion}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ShowLanguageDialog=auto
LanguageDetectionMethod=uilanguage

[Languages]
; The interface languages of the app (src/nightexpress/resources/locales).
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "uk"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt_BR"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
; Not in every Inno Setup release (it used to be an unofficial translation).
#if FileExists(CompilerPath + "Languages\ChineseSimplified.isl")
Name: "zh_CN"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; An upgrade must not keep libraries the new version no longer ships.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\NightExpress\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\NightExpress"; Filename: "{app}\NightExpress.exe"
Name: "{autodesktop}\NightExpress"; Filename: "{app}\NightExpress.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NightExpress.exe"; Description: "{cm:LaunchProgram,NightExpress}"; Flags: nowait postinstall skipifsilent
