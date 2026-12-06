; Inno-Setup-Skript für REO. Wird von build.py aufgerufen (Bilder: installer/make_images.py).
; Ablauf für Nutzer: Willkommen -> Lizenz -> Optionen -> Installieren -> Fertig (REO starten).
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{C3E1F5A2-6B8D-4E07-9A41-5F2D7C9B0E13}
AppName=REO
AppVersion={#AppVersion}
AppVerName=REO {#AppVersion}
AppPublisher=sorasonic
AppCopyright=© 2026 sorasonic
VersionInfoDescription=REO – Rechnungen einfach organisieren (Setup)
DefaultDirName={localappdata}\Programs\REO
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableWelcomePage=no
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=REO-Setup-{#AppVersion}
SetupIconFile=..\assets\reo.ico
UninstallDisplayIcon={app}\REO.exe
UninstallDisplayName=REO – Rechnungen einfach organisieren
LicenseFile=Lizenzbedingungen.txt
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
; ---- Aussehen: dunkles Modern-Design wie in der App
WizardStyle=modern dark windows11 hidebevels
WizardBackColor=#141516
WizardImageBackColor=#141516
WizardImageFile=img\wizard_100.png,img\wizard_150.png,img\wizard_200.png
WizardSmallImageFile=img\small_55.png,img\small_83.png,img\small_110.png
WizardImageStretch=no
WizardSizePercent=110

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
de.WelcomeLabel1=Willkommen bei REO
de.WelcomeLabel2=REO ordnet deine Rechnungen und Belege automatisch – erkennt Firma, Datum und Betrag, legt alles sauber ab und hilft bei der Steuer.%n%nDeine Dokumente bleiben auf deinem PC. Kein Konto, keine Cloud. Ins Internet geht REO nur, wenn du selbst Wechselkurse abrufst.%n%nDie Installation dauert weniger als eine Minute.
de.LicenseLabel=Bitte kurz lesen:
de.LicenseLabel3=Die Lizenzbedingungen findest du später auch in REO unter Einstellungen → Über REO.
de.LicenseAccepted=Ich bin &einverstanden
de.LicenseNotAccepted=Ich bin &nicht einverstanden
de.SelectTasksLabel2=Was soll REO zusätzlich einrichten?
de.FinishedHeadingLabel=Fertig – REO ist bereit
de.FinishedLabelNoIcons=REO wurde installiert.
de.FinishedLabel=REO wurde installiert und ist im Startmenü zu finden.%n%nTipp: Zieh einfach Rechnungen (PDF, Fotos, Scans) ins Fenster – REO erledigt den Rest.
de.ClickFinish=Klicke auf „Fertigstellen“.
de.ButtonNext=&Weiter
de.ButtonInstall=&Installieren
de.ButtonFinish=&Fertigstellen

[CustomMessages]
de.SendTo=Im Rechtsklick-Menü unter „Senden an“ (Dateien schnell an REO schicken)
en.SendTo=Add to the "Send to" menu
de.Extras=Optionen:
en.Extras=Options:
de.Desktop=Verknüpfung auf dem Desktop
en.Desktop=Desktop shortcut
de.LaunchNow=REO jetzt starten
en.LaunchNow=Launch REO now

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"; GroupDescription: "{cm:Extras}"
Name: "sendto"; Description: "{cm:SendTo}"; GroupDescription: "{cm:Extras}"

[Files]
Source: "..\dist\REO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; alte Programmdateien bei Updates entfernen (Bibliothek & Einstellungen bleiben)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\REO"; Filename: "{app}\REO.exe"; Comment: "Rechnungen einfach organisieren"
Name: "{autodesktop}\REO"; Filename: "{app}\REO.exe"; Tasks: desktopicon
Name: "{usersendto}\REO"; Filename: "{app}\REO.exe"; Tasks: sendto

[Run]
Filename: "{app}\REO.exe"; Description: "{cm:LaunchNow}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im REO.exe"; Flags: runhidden; RunOnceId: "KillREO"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im REO.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;

// Bei Updates (REO schon installiert): Willkommen, Lizenz und Optionen überspringen
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
#ifndef Preview
  if ((PageID = wpWelcome) or (PageID = wpLicense) or (PageID = wpSelectTasks)) and
     FileExists(ExpandConstant('{localappdata}\Programs\REO\REO.exe')) then
    Result := True;
#endif
end;
