; StudyFlow — kreator instalacji i odinstalowania (Inno Setup 6.7+).
;
; Kompilacja:  ISCC installer\StudyFlow.iss [/DAppVersion=0.9.0] [/DUvVersion=… /DUvSha256=…]
; Wynik:       dist\StudyFlow-Setup.exe
;
; Co robi:
; - pliki aplikacji są w środku (kilka MB), więc wersja instalatora = wersja aplikacji;
; - z internetu pobiera tylko to, czego brakuje: uv (oficjalne wydanie, sprawdzana suma SHA-256),
;   a uv — Pythona i biblioteki z uv.lock (też ze sprawdzaniem sum);
; - instaluje na konto użytkownika, bez uprawnień administratora (%LOCALAPPDATA%\Programs\StudyFlow);
; - ponowne uruchomienie = aktualizacja (ten sam folder i opcje), a z aplikacji: tryb cichy (/SILENT);
; - deinstalator (Ustawienia → Aplikacje) pyta, czy usunąć też silnik mowy i ustawienia. Projekty zostają zawsze.
; Opcje wybrane w kreatorze trafiają do {app}\installer.json — aplikacja stosuje je przy pierwszym starcie
; (studyflow/firstrun.py). AppId musi być równy winapp.SETUP_APP_ID.

#if Ver < EncodeVer(6, 7, 0)
  #error Potrzebny Inno Setup 6.7 lub nowszy (CreateCustomForm z rozmiarem, ExecAndLogOutput)
#endif
#ifndef AppVersion
  #define AppVersion "0.9.0"
#endif
#ifndef UvVersion
  #define UvVersion "0.13.10"
#endif
#ifndef UvSha256
  #define UvSha256 "297b3881fe1adfb922becc2c1613202abb41dc83ea5ff43d472aa087ca1f8683"
#endif
; numer w zasobach pliku musi być liczbowy: „0.8.0-rc1” → 0.8.0
#if Pos("-", AppVersion) > 0
  #define NumVersion Copy(AppVersion, 1, Pos("-", AppVersion) - 1)
#else
  #define NumVersion AppVersion
#endif
#define AppGuid "3C968B27-3420-4C1A-A4EA-2A24AC53A113"
#define Repo "stasiron/StudyFlow"
#define Publisher "Stanislaw Zelasko"

[Setup]
AppId={{{#AppGuid}}
AppName=StudyFlow
AppVersion={#AppVersion}
AppVerName=StudyFlow {#AppVersion}
AppPublisher={#Publisher}
AppCopyright=© 2026 {#Publisher} (MIT)
AppPublisherURL=https://github.com/{#Repo}
AppSupportURL=https://github.com/{#Repo}/issues
AppUpdatesURL=https://github.com/{#Repo}/releases
AppComments=Nauka z nagrań zajęć: transkrypcja, lekcje z Claude, strona nauki
VersionInfoVersion={#NumVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoDescription=Instalator StudyFlow
DefaultDirName={autopf}\StudyFlow
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
UsePreviousTasks=yes
UsePreviousLanguage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
WizardSizePercent=110
WizardImageFile=images\wizard.bmp,images\wizard-150.bmp,images\wizard-200.bmp
WizardSmallImageFile=images\wizard-small.bmp,images\wizard-small-150.bmp,images\wizard-small-200.bmp
SetupIconFile=..\studyflow\resources\icon\studyflow.ico
UninstallDisplayIcon={app}\studyflow\resources\icon\studyflow.ico
UninstallDisplayName=StudyFlow
LicenseFile=..\LICENSE
ShowLanguageDialog=auto
CloseApplications=no
RestartApplications=no
SetupLogging=yes
; RedirectionGuard (domyślnie włączony w Inno 6.7) blokuje uv przy zakładaniu dowiązania do wersji Pythona
; (os error 448). Instalator działa bez uprawnień administratora i pisze tylko do folderów użytkownika,
; więc ta ochrona (przed podstawionymi dowiązaniami w miejscach wspólnych) niczego tu nie zabezpiecza.
RedirectionGuard=no
OutputDir=..\dist
OutputBaseFilename=StudyFlow-Setup
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"; InfoBeforeFile: "informacje.pl.txt"
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "informacje.en.txt"

[CustomMessages]
pl.WelcomeUpgrade=Zaktualizuję StudyFlow z wersji %1 do %2.%n%nTwoje projekty, nagrania, lekcje i ustawienia zostaną nietknięte, a przed pierwszym uruchomieniem nowej wersji StudyFlow sam zrobi ich kopię zapasową.%n%nKliknij Dalej, aby kontynuować.
en.WelcomeUpgrade=StudyFlow will be updated from version %1 to %2.%n%nYour projects, recordings, lessons and settings stay untouched, and StudyFlow backs them up before the new version first runs.%n%nClick Next to continue.
pl.OldVersion=wcześniejszej
en.OldVersion=an earlier one
pl.GroupShortcuts=Skróty:
en.GroupShortcuts=Shortcuts:
pl.GroupMore=Przy pierwszym uruchomieniu:
en.GroupMore=On first start:
pl.TaskAutostart=Uruchamiaj StudyFlow razem z Windows (w zasobniku przy zegarze — lekcje „Komplet” robią się same)
en.TaskAutostart=Start StudyFlow with Windows (in the tray — "Complete" lessons are made automatically)
pl.TaskWhisperGpu=Zainstaluj rozpoznawanie mowy (Whisper) — wykryto %1, wersja szybka, ok. 8 GB do pobrania
en.TaskWhisperGpu=Install speech recognition (Whisper) — %1 detected, fast version, about 8 GB to download
pl.TaskWhisperCpu=Zainstaluj rozpoznawanie mowy (Whisper) — brak karty NVIDIA, wersja na procesor (wolniejsza), ok. 3,5 GB do pobrania
en.TaskWhisperCpu=Install speech recognition (Whisper) — no NVIDIA card, CPU version (slower), about 3.5 GB to download
pl.ClaudeTitle=Claude Code
en.ClaudeTitle=Claude Code
pl.ClaudeSub=Lekcje i rozmowy z Claude potrzebują programu Claude Code.
en.ClaudeSub=Lessons and chats with Claude need the Claude Code program.
pl.ClaudeMissing=Nie znalazłem Claude Code na tym komputerze.%n%nStudyFlow działa bez niego (nagrania, transkrypcje, plan zajęć, strona nauki), ale do robienia lekcji i rozmów z Claude potrzebny jest Claude Code i płatna subskrypcja Claude (Pro, Max, Team lub Enterprise).%n%nClaude Code instalujesz sam z oficjalnej strony Anthropic — kliknij przycisk poniżej, zainstaluj go według instrukcji i zaloguj się swoim kontem. Możesz to zrobić teraz albo później (StudyFlow przypomni o tym w Ustawieniach).
en.ClaudeMissing=Claude Code was not found on this computer.%n%nStudyFlow works without it (recordings, transcripts, timetable, study site), but making lessons and chatting with Claude needs Claude Code and a paid Claude subscription (Pro, Max, Team or Enterprise).%n%nYou install Claude Code yourself from Anthropic's official site — click the button below, follow the instructions and sign in with your account. You can do it now or later (StudyFlow will remind you in Settings).
pl.ClaudeFoundNow=✓ Claude Code jest zainstalowany. Po instalacji zaloguj się nim swoim kontem Claude, jeśli jeszcze tego nie zrobiłeś.
en.ClaudeFoundNow=✓ Claude Code is installed. Sign in with your Claude account if you have not done so yet.
pl.ClaudeOpen=Otwórz oficjalną instrukcję instalacji
en.ClaudeOpen=Open the official install guide
pl.ClaudeRecheck=Sprawdź ponownie
en.ClaudeRecheck=Check again
pl.DownloadDesc=Pobieram program uv (instaluje Pythona i biblioteki StudyFlow).
en.DownloadDesc=Downloading uv (it installs Python and StudyFlow's libraries).
pl.MemoDownload=Pobierane z internetu:
en.MemoDownload=Downloaded from the internet:
pl.MemoRuntime=Python i biblioteki StudyFlow (ok. 120 MB)
en.MemoRuntime=Python and StudyFlow's libraries (about 120 MB)
pl.MemoWhisper=rozpoznawanie mowy — przy pierwszym uruchomieniu, w tle
en.MemoWhisper=speech recognition — on first start, in the background
pl.MemoClaude=Claude Code:
en.MemoClaude=Claude Code:
pl.MemoClaudeOk=zainstalowany
en.MemoClaudeOk=installed
pl.MemoClaudeMissing=nie znaleziono — zainstalujesz go później z claude.com/claude-code
en.MemoClaudeMissing=not found — install it later from claude.com/claude-code
pl.StatusRuntime=Instaluję Pythona i biblioteki — to może potrwać kilka minut…
en.StatusRuntime=Installing Python and libraries — this can take a few minutes…
pl.SyncFailed=Nie udało się zainstalować Pythona i bibliotek (kod %1).%n%nSprawdź połączenie z internetem i uruchom instalator ponownie — dokończy instalację. Szczegóły są w dzienniku:%n%2
en.SyncFailed=Installing Python and libraries failed (code %1).%n%nCheck your internet connection and run the installer again — it will finish the installation. Details are in the log:%n%2
pl.UvExtractFailed=Nie udało się rozpakować programu uv.
en.UvExtractFailed=Could not unpack uv.
pl.AppRunning=StudyFlow jest teraz włączony.%n%nZamknąć go, żeby kontynuować? Trwające transkrypcje i lekcje zostaną przerwane (dokończysz je po ponownym uruchomieniu).
en.AppRunning=StudyFlow is running.%n%nClose it to continue? Running transcriptions and lessons will be interrupted (you can finish them after restarting).
pl.AppRunningAbort=Zamknij StudyFlow (prawy przycisk na ikonie przy zegarze → Zakończ StudyFlow) i spróbuj ponownie.
en.AppRunningAbort=Close StudyFlow (right-click the tray icon → Quit StudyFlow) and try again.
pl.ShowWhatsNew=Pokaż, co nowego w tej wersji
en.ShowWhatsNew=Show what's new in this version
pl.UninstTitle=Co jeszcze usunąć?
en.UninstTitle=What else to remove?
pl.UninstInfo=Usuwam program StudyFlow, jego skróty i wpis w Aplikacjach.%n%nTwoje projekty (foldery z nagraniami, transkrypcjami i lekcjami) i kopie zapasowe zostają na dysku — nic z nich nie usuwam.
en.UninstInfo=StudyFlow, its shortcuts and its Apps entry will be removed.%n%nYour projects (folders with recordings, transcripts and lessons) and backups stay on disk — nothing in them is removed.
pl.UninstEngine=Usuń też rozpoznawanie mowy: silnik i modele (%1)
en.UninstEngine=Also remove speech recognition: engine and models (%1)
pl.UninstSettings=Usuń też ustawienia i listę projektów (%1) — kopie zapasowe zostają
en.UninstSettings=Also remove settings and the project list (%1) — backups are kept
pl.UninstButton=Odinstaluj
en.UninstButton=Uninstall

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:GroupShortcuts}"
Name: "autostart"; Description: "{cm:TaskAutostart}"; GroupDescription: "{cm:GroupMore}"
Name: "whisper"; Description: "{code:WhisperTaskText}"; GroupDescription: "{cm:GroupMore}"

[InstallDelete]
; aktualizacja: stary kod pakietu znika w całości (usunięte moduły nie zostają), środowisko .venv zostaje
Type: filesandordirs; Name: "{app}\studyflow"
; pozostałości po dawnym instalatorze-skrypcie
Type: files; Name: "{app}\instaluj.ps1"
Type: files; Name: "{app}\install.ps1"
Type: files; Name: "{app}\Zainstaluj.bat"
Type: files; Name: "{app}\StudyFlow-Instalator.cmd"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\scripts"

[Files]
Source: "..\studyflow\*"; DestDir: "{app}\studyflow"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
Source: "..\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\uv.lock"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\.python-version"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.pl.md"; DestDir: "{app}"; DestName: "README.md"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\StudyFlow.bat"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\StudyFlow"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m studyflow"; WorkingDir: "{app}"; IconFilename: "{app}\studyflow\resources\icon\studyflow.ico"; Comment: "StudyFlow — nauka z nagrań zajęć"; AppUserModelID: "StudyFlow.App"
Name: "{autodesktop}\StudyFlow"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m studyflow"; WorkingDir: "{app}"; IconFilename: "{app}\studyflow\resources\icon\studyflow.ico"; Comment: "StudyFlow — nauka z nagrań zajęć"; AppUserModelID: "StudyFlow.App"; Tasks: desktopicon

[Registry]
; studyflow://open?project=…&view=… — klik w powiadomienie Windows otwiera aplikację (winapp.PROTOCOL)
Root: HKCU; Subkey: "Software\Classes\studyflow"; ValueType: string; ValueName: ""; ValueData: "URL:StudyFlow"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\studyflow"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\studyflow\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\studyflow\resources\icon\studyflow.ico,0"
Root: HKCU; Subkey: "Software\Classes\studyflow\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\.venv\Scripts\pythonw.exe"" -m studyflow --url ""%1"""

[Run]
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m studyflow"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,StudyFlow}"; Flags: nowait postinstall skipifsilent; Check: CanLaunch
Filename: "https://github.com/{#Repo}/releases/tag/v{#AppVersion}"; Description: "{cm:ShowWhatsNew}"; Flags: shellexec nowait postinstall skipifsilent unchecked
; aktualizacja z aplikacji (/SILENT): po instalacji StudyFlow wraca sam i mówi, co nowego
; (postinstall: dopiero po instalacji Pythona i bibliotek w ssPostInstall; skipifnotsilent: tylko w trybie cichym)
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m studyflow --updated"; WorkingDir: "{app}"; Flags: nowait postinstall skipifnotsilent; Check: SilentRelaunch

[UninstallDelete]
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\studyflow"
Type: files; Name: "{app}\installer.json"
Type: dirifempty; Name: "{app}"

[Code]
const
  SetupUninstKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#AppGuid}_is1';
  OldUninstKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\StudyFlow';
  UvZipUrl = 'https://github.com/astral-sh/uv/releases/download/{#UvVersion}/uv-x86_64-pc-windows-msvc.zip';
  ClaudeUrl = 'https://claude.com/claude-code';

var
  GpuName: String;
  ClaudeFound: Boolean;
  ClaudePage: TWizardPage;
  ClaudeText: TNewStaticText;
  ClaudeOpenBtn, ClaudeCheckBtn: TNewButton;
  DownloadPage: TDownloadWizardPage;
  UvExe: String;
  SyncFailed: Boolean;
  PrevVersion: String;
  IsUpgrade: Boolean;
  RemoveEngine, RemoveSettings: Boolean;

function SetEnvironmentVariable(lpName, lpValue: String): BOOL;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

// ------------------------------------------------------------------ wykrywanie sprzętu i programów
function DetectNvidia(): String;
var
  Locator, Service, Items, Item: Variant;
  I: Integer;
  Name: String;
begin
  Result := '';
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Service.ExecQuery('SELECT Name FROM Win32_VideoController');
    for I := 0 to Items.Count - 1 do
    begin
      Item := Items.ItemIndex(I);
      if not VarIsNull(Item.Name) then
      begin
        Name := Item.Name;
        if Pos('NVIDIA', Uppercase(Name)) > 0 then
        begin
          Result := Name;
          Exit;
        end;
      end;
    end;
  except
    Log('Wykrywanie karty graficznej: ' + GetExceptionMessage);
  end;
end;

function FindClaude(): Boolean;
begin
  Result := FileExists(ExpandConstant('{%USERPROFILE}\.local\bin\claude.exe'))
    or FileExists(ExpandConstant('{userappdata}\npm\claude.cmd'))
    or (FileSearch('claude.exe', GetEnv('PATH')) <> '')
    or (FileSearch('claude.cmd', GetEnv('PATH')) <> '');
end;

function WhisperTaskText(Param: String): String;
begin
  if GpuName <> '' then
    Result := FmtMessage(CustomMessage('TaskWhisperGpu'), [GpuName])
  else
    Result := CustomMessage('TaskWhisperCpu');
end;

function CanLaunch(): Boolean;
begin
  Result := not SyncFailed;
end;

function SilentRelaunch(): Boolean;
begin
  Result := WizardSilent() and not SyncFailed;
end;

// ------------------------------------------------------------------ działający StudyFlow
function AppPids(): String;
var
  Locator, Service, Items, Item: Variant;
  I, Pid: Integer;
  Dir, Path: String;
begin
  Result := '';
  Dir := Lowercase(AddBackslash(ExpandConstant('{app}')));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process ' +
      'WHERE Name = ''python.exe'' OR Name = ''pythonw.exe'' OR Name = ''uv.exe''');
    for I := 0 to Items.Count - 1 do
    begin
      Item := Items.ItemIndex(I);
      if not VarIsNull(Item.ExecutablePath) then
      begin
        Path := Item.ExecutablePath;
        Path := Lowercase(Path);
        Pid := Item.ProcessId;
        if Pos(Dir, Path) = 1 then
          Result := Result + ' ' + IntToStr(Pid);
      end;
    end;
  except
    Log('Szukanie procesów StudyFlow: ' + GetExceptionMessage);
  end;
  Result := Trim(Result);
end;

// bez /T: przy aktualizacji z aplikacji ten instalator jest jej procesem potomnym i zabiłby sam siebie
procedure KillPids(Pids: String);
var
  Code, P: Integer;
  One: String;
begin
  Pids := Pids + ' ';
  while Trim(Pids) <> '' do
  begin
    P := Pos(' ', Pids);
    One := Trim(Copy(Pids, 1, P - 1));
    Delete(Pids, 1, P);
    if One <> '' then
      Exec(ExpandConstant('{sys}\taskkill.exe'), '/PID ' + One + ' /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;

function CloseRunningApp(Ask: Boolean): String;
var
  Code, I: Integer;
  Py: String;
  Silent: Boolean;
begin
  Result := '';
  if AppPids() = '' then
    Exit;
  if IsUninstaller() then
    Silent := UninstallSilent()
  else
    Silent := WizardSilent();
  // tryb cichy (aktualizacja z aplikacji): użytkownik już się zgodził w aplikacji — zamykamy bez pytania
  if Ask and not Silent then
  begin
    if SuppressibleMsgBox(CustomMessage('AppRunning'), mbConfirmation, MB_YESNO, IDYES) <> IDYES then
    begin
      Result := CustomMessage('AppRunningAbort');
      Exit;
    end;
  end;
  Py := ExpandConstant('{app}\.venv\Scripts\python.exe');
  if FileExists(Py) then
    Exec(Py, '-m studyflow --quit', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
  // --quit z wersji do 0.8.1 nie czeka na zamknięcie okien, więc czekamy tutaj (do ok. 15 s)
  for I := 1 to 60 do
  begin
    if AppPids() = '' then
      Exit;
    Sleep(250);
  end;
  KillPids(AppPids());
  for I := 1 to 20 do
  begin
    if AppPids() = '' then
      Exit;
    Sleep(250);
  end;
  Result := CustomMessage('AppRunningAbort');
end;

// ------------------------------------------------------------------ kreator
procedure OpenClaudeClick(Sender: TObject);
var
  Code: Integer;
begin
  ShellExec('open', ClaudeUrl, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure ShowClaudeState();
begin
  if ClaudeFound then
    ClaudeText.Caption := CustomMessage('ClaudeFoundNow')
  else
    ClaudeText.Caption := CustomMessage('ClaudeMissing');
  ClaudeOpenBtn.Top := ClaudeText.Top + ClaudeText.Height + ScaleY(18);
  ClaudeCheckBtn.Top := ClaudeOpenBtn.Top;
  ClaudeOpenBtn.Visible := not ClaudeFound;
  ClaudeCheckBtn.Visible := not ClaudeFound;
end;

procedure CheckClaudeClick(Sender: TObject);
begin
  ClaudeFound := FindClaude();
  ShowClaudeState();
end;

function InitializeSetup(): Boolean;
var
  V: String;
begin
  GpuName := DetectNvidia();
  ClaudeFound := FindClaude();
  IsUpgrade := RegQueryStringValue(HKCU, SetupUninstKey, 'DisplayVersion', V);
  if not IsUpgrade then
    IsUpgrade := RegQueryStringValue(HKCU, OldUninstKey, 'DisplayVersion', V);
  PrevVersion := V;
  Result := True;
end;

procedure InitializeWizard();
begin
  if IsUpgrade then
  begin
    if PrevVersion = '' then
      PrevVersion := CustomMessage('OldVersion');
    WizardForm.WelcomeLabel2.Caption := FmtMessage(CustomMessage('WelcomeUpgrade'), [PrevVersion, '{#AppVersion}']);
  end;

  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), CustomMessage('DownloadDesc'), nil);

  ClaudePage := CreateCustomPage(wpSelectTasks, CustomMessage('ClaudeTitle'), CustomMessage('ClaudeSub'));
  ClaudeText := TNewStaticText.Create(ClaudePage);
  ClaudeText.Parent := ClaudePage.Surface;
  ClaudeText.AutoSize := True;
  ClaudeText.WordWrap := True;
  ClaudeText.Width := ClaudePage.SurfaceWidth;
  ClaudeOpenBtn := TNewButton.Create(ClaudePage);
  ClaudeOpenBtn.Parent := ClaudePage.Surface;
  ClaudeOpenBtn.Caption := CustomMessage('ClaudeOpen');
  ClaudeOpenBtn.Width := ScaleX(250);
  ClaudeOpenBtn.Height := WizardForm.NextButton.Height;
  ClaudeOpenBtn.OnClick := @OpenClaudeClick;
  ClaudeCheckBtn := TNewButton.Create(ClaudePage);
  ClaudeCheckBtn.Parent := ClaudePage.Surface;
  ClaudeCheckBtn.Caption := CustomMessage('ClaudeRecheck');
  ClaudeCheckBtn.Width := ScaleX(140);
  ClaudeCheckBtn.Height := WizardForm.NextButton.Height;
  ClaudeCheckBtn.Left := ClaudeOpenBtn.Left + ClaudeOpenBtn.Width + ScaleX(10);
  ClaudeCheckBtn.OnClick := @CheckClaudeClick;
  ShowClaudeState();
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = ClaudePage.ID) and ClaudeFound then
    Result := True;
  // aktualizacja: licencja i informacje były już zaakceptowane przy instalacji
  if IsUpgrade and ((PageID = wpLicense) or (PageID = wpInfoBefore)) then
    Result := True;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine;
  if MemoTasksInfo <> '' then
    Result := Result + MemoTasksInfo + NewLine + NewLine;
  Result := Result + CustomMessage('MemoDownload') + NewLine + Space + CustomMessage('MemoRuntime') + NewLine;
  if WizardIsTaskSelected('whisper') then
    Result := Result + Space + CustomMessage('MemoWhisper') + NewLine;
  Result := Result + NewLine + CustomMessage('MemoClaude') + NewLine + Space;
  if ClaudeFound then
    Result := Result + CustomMessage('MemoClaudeOk')
  else
    Result := Result + CustomMessage('MemoClaudeMissing');
end;

function FindFileIn(Dir, Name: String): String;
var
  F: TFindRec;
begin
  Result := '';
  if FileExists(AddBackslash(Dir) + Name) then
  begin
    Result := AddBackslash(Dir) + Name;
    Exit;
  end;
  if FindFirst(AddBackslash(Dir) + '*', F) then
  try
    repeat
      if (F.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and (F.Attributes and FILE_ATTRIBUTE_REPARSE_POINT = 0)
        and (F.Name <> '.') and (F.Name <> '..') then
      begin
        Result := FindFileIn(AddBackslash(Dir) + F.Name, Name);
        if Result <> '' then
          Exit;
      end;
    until not FindNext(F);
  finally
    FindClose(F);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Code: Integer;
  Zip, Dest: String;
begin
  Result := True;
  if CurPageID <> wpReady then
    Exit;
  // uv: przy aktualizacji jest już w środowisku aplikacji (zależność z uv.lock), inaczej oficjalne wydanie
  UvExe := ExpandConstant('{app}\.venv\Scripts\uv.exe');
  if FileExists(UvExe) then
    Exit;
  DownloadPage.Clear;
  DownloadPage.Add(UvZipUrl, 'uv.zip', '{#UvSha256}');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
      Zip := ExpandConstant('{tmp}\uv.zip');
      Dest := ExpandConstant('{tmp}\uv');
      // tar.exe jest w Windows od 10 1803; Expand-Archive zawodził, gdy instalator startował z PowerShella 7
      ForceDirectories(Dest);
      if not Exec(ExpandConstant('{sys}\tar.exe'), '-xf "' + Zip + '" -C "' + Dest + '"', '', SW_HIDE,
        ewWaitUntilTerminated, Code) or (Code <> 0) then
        RaiseException(CustomMessage('UvExtractFailed'));
      UvExe := FindFileIn(Dest, 'uv.exe');
      if UvExe = '' then
        RaiseException(CustomMessage('UvExtractFailed'));
    except
      if not DownloadPage.AbortedByUser then
        SuppressibleMsgBox(AddPeriod(GetExceptionMessage), mbCriticalError, MB_OK, IDOK);
      Result := False;
    end;
  finally
    DownloadPage.Hide;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := CloseRunningApp(True);
end;

// ------------------------------------------------------------------ instalacja Pythona i bibliotek
procedure SyncLog(const S: String; const Error, FirstLine: Boolean);
begin
  Log('uv: ' + S);  // pełny przebieg w dzienniku instalatora (przy błędzie to jedyny ślad)
  if Trim(S) <> '' then
    WizardForm.FilenameLabel.Caption := Trim(S);
end;

procedure InstallRuntime();
var
  Code: Integer;
  Ok: Boolean;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('StatusRuntime');
  WizardForm.FilenameLabel.Caption := '';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  // te same miejsca co w aplikacji (config.apply_uv_env) — deinstalator je zna
  SetEnvironmentVariable('UV_PYTHON_INSTALL_DIR', ExpandConstant('{localappdata}\StudyFlow\python'));
  SetEnvironmentVariable('UV_CACHE_DIR', ExpandConstant('{localappdata}\StudyFlow\uv-cache'));
  SetEnvironmentVariable('UV_NO_PROGRESS', '1');
  Log('Uruchamiam: ' + UvExe + ' sync (w ' + ExpandConstant('{app}') + ')');
  Ok :=ExecAndLogOutput(UvExe, 'sync --frozen --no-dev --python-preference only-managed', ExpandConstant('{app}'),
    SW_HIDE, ewWaitUntilTerminated, Code, @SyncLog);
  WizardForm.ProgressGauge.Style := npbstNormal;
  if not Ok or (Code <> 0) then
  begin
    SyncFailed := True;
    SuppressibleMsgBox(FmtMessage(CustomMessage('SyncFailed'), [IntToStr(Code), ExpandConstant('{log}')]),
      mbCriticalError, MB_OK, IDOK);
  end;
end;

function JsonBool(B: Boolean): String;
begin
  if B then
    Result := 'true'
  else
    Result := 'false';
end;

procedure WriteInstallerJson();
var
  Whisper: String;
begin
  Whisper := 'null';
  if WizardIsTaskSelected('whisper') then
  begin
    if GpuName <> '' then
      Whisper := '"cuda"'
    else
      Whisper := '"cpu"';
  end;
  SaveStringToFile(ExpandConstant('{app}\installer.json'),
    '{"version": "{#AppVersion}", "desktop": ' + JsonBool(WizardIsTaskSelected('desktopicon')) +
    ', "autostart": ' + JsonBool(WizardIsTaskSelected('autostart')) + ', "whisper": ' + Whisper + '}' + #13#10, False);
end;

procedure RemoveOldUninstallEntry();
var
  Loc: String;
begin
  // wpis po dawnym instalatorze-skrypcie dla tego samego folderu — zostaje tylko wpis tego instalatora
  if RegQueryStringValue(HKCU, OldUninstKey, 'InstallLocation', Loc) and
    (CompareText(RemoveBackslash(Loc), RemoveBackslash(ExpandConstant('{app}'))) = 0) then
    RegDeleteKeyIncludingSubkeys(HKCU, OldUninstKey);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    RemoveOldUninstallEntry();
  if CurStep = ssPostInstall then
  begin
    InstallRuntime();
    WriteInstallerJson();
  end;
end;

// ------------------------------------------------------------------ odinstalowanie
function DirSize(Dir: String): Int64;
var
  F: TFindRec;
begin
  Result := 0;
  if FindFirst(AddBackslash(Dir) + '*', F) then
  try
    repeat
      if (F.Name = '.') or (F.Name = '..') or (F.Attributes and FILE_ATTRIBUTE_REPARSE_POINT <> 0) then
        Continue;
      if F.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
        Result := Result + DirSize(AddBackslash(Dir) + F.Name)
      else
        Result := Result + Int64(F.SizeHigh) * 4294967296 + F.SizeLow;
    until not FindNext(F);
  finally
    FindClose(F);
  end;
end;

function SizeText(Bytes: Int64): String;
begin
  if Bytes >= 1073741824 then
    Result := Format('%.1f GB', [Bytes / 1073741824.0])
  else
    Result := Format('%d MB', [Bytes div 1048576]);
end;

procedure AskUninstallOptions();
var
  Form: TSetupForm;
  Info: TNewStaticText;
  CbEngine, CbSettings: TNewCheckBox;
  OkBtn: TNewButton;
  EngineDir, SettingsDir: String;
  Y: Integer;
begin
  EngineDir := ExpandConstant('{localappdata}\StudyFlow');
  SettingsDir := ExpandConstant('{userappdata}\StudyFlow');
  Form := CreateCustomForm(ScaleX(480), ScaleY(200), False, False);
  try
    Form.Caption := CustomMessage('UninstTitle');
    Form.Position := poScreenCenter;

    Info := TNewStaticText.Create(Form);
    Info.Parent := Form;
    Info.Left := ScaleX(16);
    Info.Top := ScaleY(16);
    Info.AutoSize := True;
    Info.WordWrap := True;
    Info.Width := Form.ClientWidth - ScaleX(32);
    Info.Caption := CustomMessage('UninstInfo');
    Y := Info.Top + Info.Height + ScaleY(16);

    CbEngine := TNewCheckBox.Create(Form);
    CbEngine.Parent := Form;
    CbEngine.Left := ScaleX(16);
    CbEngine.Top := Y;
    CbEngine.Width := Form.ClientWidth - ScaleX(32);
    CbEngine.Height := ScaleY(22);
    CbEngine.Caption := FmtMessage(CustomMessage('UninstEngine'), [SizeText(DirSize(EngineDir + '\engine') + DirSize(EngineDir + '\models') + DirSize(EngineDir + '\python'))]);
    CbEngine.Enabled := DirExists(EngineDir + '\engine') or DirExists(EngineDir + '\models');
    Y := Y + ScaleY(28);

    CbSettings := TNewCheckBox.Create(Form);
    CbSettings.Parent := Form;
    CbSettings.Left := ScaleX(16);
    CbSettings.Top := Y;
    CbSettings.Width := Form.ClientWidth - ScaleX(32);
    CbSettings.Height := ScaleY(22);
    CbSettings.Caption := FmtMessage(CustomMessage('UninstSettings'), [SizeText(DirSize(SettingsDir) - DirSize(SettingsDir + '\kopie'))]);
    CbSettings.Enabled := DirExists(SettingsDir);
    Y := Y + ScaleY(40);

    OkBtn := TNewButton.Create(Form);
    OkBtn.Parent := Form;
    OkBtn.Caption := CustomMessage('UninstButton');
    OkBtn.Width := ScaleX(120);
    OkBtn.Height := ScaleY(28);
    OkBtn.Left := Form.ClientWidth - OkBtn.Width - ScaleX(16);
    OkBtn.Top := Y;
    OkBtn.ModalResult := mrOk;
    OkBtn.Default := True;
    Form.ClientHeight := Y + OkBtn.Height + ScaleY(16);
    Form.ActiveControl := OkBtn;

    Form.ShowModal();
    RemoveEngine := CbEngine.Checked;
    RemoveSettings := CbSettings.Checked;
  finally
    Form.Free();
  end;
end;

// ustawienia i lista projektów znikają, ale kopie zapasowe projektów (podfolder „kopie”) zostają zawsze
procedure RemoveSettingsKeepBackups(Dir: String);
var
  F: TFindRec;
  Path: String;
begin
  if FindFirst(AddBackslash(Dir) + '*', F) then
  try
    repeat
      if (F.Name = '.') or (F.Name = '..') or (CompareText(F.Name, 'kopie') = 0) then
        Continue;
      Path := AddBackslash(Dir) + F.Name;
      if F.Attributes and FILE_ATTRIBUTE_REPARSE_POINT <> 0 then
        RemoveDir(Path)  // samo dowiązanie, nie to, na co wskazuje
      else if F.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
        DelTree(Path, True, True, True)
      else
        DeleteFile(Path);
    until not FindNext(F);
  finally
    FindClose(F);
  end;
  RemoveDir(Dir);  // tylko gdy pusty (bez kopii)
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Local, Py: String;
begin
  Local := ExpandConstant('{localappdata}\StudyFlow');
  if CurUninstallStep = usUninstall then
  begin
    if not UninstallSilent() then
      AskUninstallOptions();
    CloseRunningApp(False);
    // skróty projektów na pulpicie, autostart, lista skoków (winapp.uninstall)
    Py := ExpandConstant('{app}\.venv\Scripts\python.exe');
    if FileExists(Py) then
      Exec(Py, '-m studyflow --uninstall --quiet', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
  end;
  if CurUninstallStep = usPostUninstall then
  begin
    DelTree(Local + '\uv-cache', True, True, True);
    DelTree(Local + '\webview', True, True, True);
    DelTree(Local + '\running', True, True, True);
    DelTree(Local + '\aktualizacje', True, True, True);
    DeleteFile(Local + '\studyflow.log');
    DeleteFile(Local + '\update.json');
    DeleteFile(Local + '\instalator.json');
    if RemoveEngine then
    begin
      DelTree(Local + '\engine', True, True, True);
      DelTree(Local + '\models', True, True, True);
    end;
    // Python z instalatora jest potrzebny tylko silnikowi mowy, gdy ten zostaje
    if RemoveEngine or not DirExists(Local + '\engine\.venv') then
      DelTree(Local + '\python', True, True, True);
    RemoveDir(Local);
    if RemoveSettings then
      RemoveSettingsKeepBackups(ExpandConstant('{userappdata}\StudyFlow'));
  end;
end;
