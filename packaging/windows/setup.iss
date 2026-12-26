[Setup]
AppId=GCodeUltra.LocalAlpha
AppName=GCodeUltra
AppVersion=1.1.0
DefaultDirName={localappdata}\Programs\GCodeUltra
DefaultGroupName=GCodeUltra
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
WizardStyle=modern
SetupIconFile=gcu.ico
UninstallDisplayIcon={app}\GCodeUltra.exe
OutputDir=..\..\release
OutputBaseFilename=GCodeUltra-Setup
Compression=lzma2/fast
SolidCompression=yes
ChangesEnvironment=not IsStaging
Uninstallable=not IsStaging
CreateUninstallRegKey=not IsStaging
UsePreviousAppDir=no
DisableProgramGroupPage=yes
[Languages]
Name: tr; MessagesFile: "compiler:Languages\Turkish.isl"
Name: en; MessagesFile: "compiler:Default.isl"
[Files]
Source: "..\..\dist\GCodeUltra\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"
Source: "..\..\README.tr.md"; DestDir: "{app}"
Source: "..\..\docs\images\*"; DestDir: "{app}\docs\images"
Source: "..\..\docs\operations.md"; DestDir: "{app}\docs"
Source: "..\..\LICENSE"; DestDir: "{app}"
Source: "..\..\SECURITY.md"; DestDir: "{app}"
Source: "..\..\CONTRIBUTING.md"; DestDir: "{app}"
Source: "..\..\docs\UNINSTALL.md"; DestDir: "{app}\docs"
Source: "..\..\third_party\*"; DestDir: "{app}\third_party"; Flags: recursesubdirs
[Icons]
Name: "{group}\GCodeUltra"; Filename: "{app}\GCodeUltra.exe"; Check: not IsStaging
Name: "{userdesktop}\GCodeUltra"; Filename: "{app}\GCodeUltra.exe"; Check: not IsStaging
[Code]
function IsStaging: Boolean;
begin
 Result := ExpandConstant('{param:GCU_STAGE|no}') = 'yes';
end;
procedure CurStepChanged(CurStep: TSetupStep);
var P,D: string;
begin
 if (CurStep <> ssPostInstall) or IsStaging then exit;
 D := ExpandConstant('{app}');
 if not RegQueryStringValue(HKCU,'Environment','Path',P) then P := '';
 if Pos(';' + Lowercase(D) + ';', ';' + Lowercase(P) + ';') > 0 then exit;
 if FileSearch('gcu.exe',GetEnv('PATH')) <> '' then begin
   if not WizardSilent then MsgBox('gcu.exe zaten var. PATH korunuyor. ' + D,mbInformation,MB_OK);
   exit;
 end;
 if (P <> '') and (Copy(P,Length(P),1) <> ';') then P := P + ';';
 if RegWriteExpandStringValue(HKCU,'Environment','Path',P+D) then
   RegWriteStringValue(HKCU,'Software\GCodeUltra','ManagedPath',D);
end;
function InitializeUninstall(): Boolean;
var ActiveFile, StorageFile, Msg: string;
begin
 Result := True;
 if UninstallSilent then exit;
 ActiveFile := ExpandConstant('{localappdata}\GCodeUltra\active.bin');
 StorageFile := ExpandConstant('{localappdata}\GCodeUltra\storage.json');
 if FileExists(ActiveFile) or FileExists(StorageFile) then begin
   Msg := 'Uyari: Kayitli Google Cloud GPU oturumu veya kalici model deposu algilandi.' + #13#10 +
          'GCodeUltra''yi kaldirmak buluttaki ucretli kaynaklari otomatik silmez.' + #13#10 +
          'Devam etmeden once "gcu cloud stop" ve Google Cloud Console''u kontrol edin. Yine de kaldirilsin mi?';
   Result := MsgBox(Msg, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
 end;
end;
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var P,D: string; I: Integer;
begin
 if CurUninstallStep <> usUninstall then exit;
 if not RegQueryStringValue(HKCU,'Software\GCodeUltra','ManagedPath',D) or (D <> ExpandConstant('{app}')) then exit;
 if RegQueryStringValue(HKCU,'Environment','Path',P) then begin
   P := ';'+P+';';
   I := Pos(';'+D+';',P);
   if I > 0 then begin
     Delete(P,I,Length(D)+1);
     RegWriteExpandStringValue(HKCU,'Environment','Path',Copy(P,2,Length(P)-2));
   end;
 end;
 RegDeleteValue(HKCU,'Software\GCodeUltra','ManagedPath');
end;
