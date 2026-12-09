; KWDepthmapStudio - Creator and owner: Arthur Robert Schmitt.
#define StudioName "KWDepthmapStudio"
#define StudioVersion "1.0.4q"
#define StudioPublisher "Arthur Robert Schmitt"
#ifndef UpdateSource
#define UpdateSource "https://github.com/FreeSpirit63/kw-depth-map"
#endif
#ifndef NoticesDir
#define NoticesDir Stage + "\licenses"
#endif

[Setup]
AppId=DepthMapStudio.Local
AppName={#StudioName}
AppPublisher={#StudioPublisher}
AppVersion={#StudioVersion}
AppVerName={#StudioName} v{#StudioVersion}
VersionInfoVersion=1.4.0.17
VersionInfoTextVersion={#StudioVersion}
VersionInfoCompany={#StudioPublisher}
VersionInfoCopyright={#StudioPublisher}
DefaultDirName={localappdata}\Programs\{#StudioName}
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\KW-DepthmapStudio.ico
OutputBaseFilename={#StudioName}-v{#StudioVersion}-Setup
SetupIconFile=KW-DepthmapStudio.ico
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
english.NvidiaTask=Install NVIDIA acceleration (internet required; about 3.5 GB download)
german.NvidiaTask=NVIDIA-Beschleunigung installieren (Internet erforderlich; ca. 3,5 GB Download)

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
Name: "nvidia"; Description: "{cm:NvidiaTask}"; Flags: unchecked

[Files]
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"
Source: "..\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#NoticesDir}\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\vc_redist.x64.exe"; Flags: dontcopy
Source: "..\app.pyw"; DestDir: "{app}"
Source: "..\studio_language.py"; DestDir: "{app}"
Source: "..\home_art.py"; DestDir: "{app}"
Source: "..\border_studio.py"; DestDir: "{app}"
Source: "..\system_fonts.py"; DestDir: "{app}"
Source: "..\border_patterns.py"; DestDir: "{app}"
Source: "..\app_updates.py"; DestDir: "{app}"
Source: "KW-DepthmapStudio.ico"; DestDir: "{app}"
Source: "..\depth_map.py"; DestDir: "{app}"
Source: "..\depth_quality.py"; DestDir: "{app}"
Source: "..\depth_models.py"; DestDir: "{app}"
Source: "..\depth_output.py"; DestDir: "{app}"
Source: "..\image_preview.py"; DestDir: "{app}"
Source: "..\foreground.py"; DestDir: "{app}"
Source: "..\relief_mesh.py"; DestDir: "{app}"
Source: "..\bas_relief.py"; DestDir: "{app}"
Source: "..\relief_window.py"; DestDir: "{app}"
Source: "..\relief_viewer.py"; DestDir: "{app}"
Source: "..\relief_render.py"; DestDir: "{app}"
Source: "..\relief_inspector.py"; DestDir: "{app}"
Source: "..\depth_edits.py"; DestDir: "{app}"
Source: "..\depth_edit_window.py"; DestDir: "{app}"
Source: "..\depth_optimize.py"; DestDir: "{app}"
Source: "..\optimize_window.py"; DestDir: "{app}"
Source: "..\layer_relief.py"; DestDir: "{app}"
Source: "..\model_compare.py"; DestDir: "{app}"
Source: "..\tiled_depth.py"; DestDir: "{app}"
Source: "..\project_store.py"; DestDir: "{app}"
Source: "..\window_view.py"; DestDir: "{app}"
Source: "..\artwork.py"; DestDir: "{app}"
Source: "..\color_picker.py"; DestDir: "{app}"
Source: "..\image_models.py"; DestDir: "{app}"
Source: "..\image_costs.py"; DestDir: "{app}"
Source: "..\artwork_border.py"; DestDir: "{app}"
Source: "..\art_frame_editor.py"; DestDir: "{app}"
Source: "..\art_frame_project.py"; DestDir: "{app}"
Source: "..\artwork_keys.py"; DestDir: "{app}"
Source: "..\artwork_window.py"; DestDir: "{app}"
Source: "..\vector_sections.py"; DestDir: "{app}"
Source: "..\local_composition.py"; DestDir: "{app}"
Source: "..\motif_editor.py"; DestDir: "{app}"
Source: "..\README.md"; DestDir: "{app}"
Source: "install_gpu.py"; DestDir: "{app}"
Source: "{#Stage}\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__"
Source: "{#Stage}\model\*"; DestDir: "{app}\model"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\{#StudioName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-EsB ""{app}\app.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\KW-DepthmapStudio.ico"
Name: "{autodesktop}\{#StudioName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-EsB ""{app}\app.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\KW-DepthmapStudio.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\KWDepthmapStudio\Updates"; ValueType: string; ValueName: "DefaultSource"; ValueData: "{#UpdateSource}"; Flags: uninsdeletevalue uninsdeletekeyifempty

[InstallDelete]
Type: files; Name: "{app}\vector_art.py"
Type: files; Name: "{app}\vector_editor.py"
Type: files; Name: "{app}\vector_conversion.py"
Type: files; Name: "{app}\vector_convert_window.py"
Type: files; Name: "{autoprograms}\Depth Map Studio.lnk"; Check: HasPreviousName('Depth Map Studio')
Type: files; Name: "{autodesktop}\Depth Map Studio.lnk"; Check: HasPreviousName('Depth Map Studio')
Type: files; Name: "{autoprograms}\KW-DepthmapStudio.lnk"; Check: HasPreviousName('KW-DepthmapStudio')
Type: files; Name: "{autodesktop}\KW-DepthmapStudio.lnk"; Check: HasPreviousName('KW-DepthmapStudio')

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-EsB ""{app}\app.pyw"""; WorkingDir: "{app}"; Description: "Launch {#StudioName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime\depthstudio-gpu"
Type: filesandordirs; Name: "{app}\downloaded-models"

[Code]
function HasPreviousName(PreviousName: String): Boolean;
var
  DisplayName: String;
begin
  Result := RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\DepthMapStudio.Local_is1',
    'DisplayName', DisplayName) and (DisplayName = PreviousName);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Status: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{sys}\msvcp140.dll')) then
    exit;
  ExtractTemporaryFile('vc_redist.x64.exe');
  if not ShellExec('runas', ExpandConstant('{tmp}\vc_redist.x64.exe'), '/install /quiet /norestart',
    '', SW_HIDE, ewWaitUntilTerminated, Status) then
    Result := 'The included Microsoft Visual C++ runtime could not start. Approve the Windows prompt and try again.'
  else if Status = 3010 then
    NeedsRestart := True
  else if Status <> 0 then
    Result := Format('The Microsoft Visual C++ runtime failed to install (code %d).', [Status]);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Status: Integer;
  ResultOK: Boolean;
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('nvidia') then
  begin
    WizardForm.StatusLabel.Caption := 'Installing NVIDIA acceleration. This can take several minutes.';
    ResultOK := Exec(ExpandConstant('{app}\runtime\python.exe'),
      '-I "' + ExpandConstant('{app}\install_gpu.py') + '"',
      ExpandConstant('{app}'), SW_SHOW, ewWaitUntilTerminated, Status);
    if not ResultOK or (Status <> 0) then
      SuppressibleMsgBox('NVIDIA acceleration could not be installed. {#StudioName} can still run locally on the CPU.',
        mbInformation, MB_OK, IDOK);
  end;
end;
