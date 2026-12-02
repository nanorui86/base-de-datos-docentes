; Instalador de Base de Docentes (Inno Setup 6)
; Compilar con: ISCC.exe BaseDocentes.iss
; Genera: dist\Instalar_BaseDocentes.exe

#define AppName "Base de Docentes"
; Mantener sincronizado con VERSION en basedocentes/version.py (verificado por pytest)
#define AppVersion "2.5.0"
#define AppExe "BaseDocentes.exe"

[Setup]
AppId={{B45E0D0C-3E7A-4A51-9B1F-82B4D0C3E701}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
VersionInfoTextVersion={#AppVersion}
AppPublisher=Secretaría Escolar
DefaultDirName={localappdata}\BaseDocentes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Instalar_BaseDocentes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un ícono en el Escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "dist\BaseDocentes.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "LEEME.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "MANUAL.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Guía rápida (LEEME)"; Filename: "{app}\LEEME.txt"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Protocolo personalizado basedocentes:// para abrir la app con un clic desde el portal web (sin permisos de administrador)
Root: HKCU; Subkey: "Software\Classes\basedocentes"; ValueType: string; ValueName: ""; ValueData: "URL:Base de Docentes"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\basedocentes"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\basedocentes\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"",0"
Root: HKCU; Subkey: "Software\Classes\basedocentes\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"""

[UninstallDelete]
; Solo borra el puntero de ubicación; nunca toca docentes.db ni los documentos generados
Type: files; Name: "{app}\ubicacion.txt"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir {#AppName} al finalizar"; Flags: nowait postinstall skipifsilent

[Code]
var
  PaginaDatos: TInputDirWizardPage;
  LblEstadoBase: TNewStaticText;

function LeerUbicacionPrevia(): String;
var
  RutaArch: String;
  Contenido: AnsiString;
  Texto: String;
  P: Integer;
begin
  Result := '';
  RutaArch := ExpandConstant('{localappdata}\BaseDocentes\ubicacion.txt');
  if FileExists(RutaArch) and LoadStringFromFile(RutaArch, Contenido) then
  begin
    if (Length(Contenido) >= 3) and (Ord(Contenido[1]) = $EF) and (Ord(Contenido[2]) = $BB) and (Ord(Contenido[3]) = $BF) then
      Delete(Contenido, 1, 3);
    Texto := Trim(Utf8Decode(Contenido));
    P := Pos(#13, Texto);
    if P > 0 then Texto := Copy(Texto, 1, P - 1);
    P := Pos(#10, Texto);
    if P > 0 then Texto := Copy(Texto, 1, P - 1);
    Result := Trim(Texto);
  end;
end;

procedure ActualizarEstadoBase(Sender: TObject);
var
  Carpeta: String;
  EsUncIncompleta: Boolean;
begin
  Carpeta := Trim(PaginaDatos.Values[0]);
  EsUncIncompleta := (Copy(Carpeta, 1, 2) = '\\') and (Pos('\', Copy(Carpeta, 3, Length(Carpeta))) = 0);
  if Carpeta = '' then
  begin
    LblEstadoBase.Caption := 'Escribí o pegá la carpeta donde se guarda docentes.db.';
    LblEstadoBase.Font.Color := clGray;
  end
  else if EsUncIncompleta then
  begin
    LblEstadoBase.Caption := 'Escribí o pegá la ruta completa de red (ej.: \\SERVIDOR\Carpeta\BaseDocentes).';
    LblEstadoBase.Font.Color := clGray;
  end
  else if FileExists(AddBackslash(Carpeta) + 'docentes.db') then
  begin
    LblEstadoBase.Caption := 'Listo: se encontró docentes.db en esta carpeta (se conservarán todos tus datos).';
    LblEstadoBase.Font.Color := clGreen;
  end
  else
  begin
    LblEstadoBase.Caption := 'Aviso: todavía no hay un docentes.db en esa carpeta (si continuás, se creará una base nueva).';
    LblEstadoBase.Font.Color := $000066B4;
  end;
end;

procedure InitializeWizard();
var
  Previa: String;
begin
  PaginaDatos := CreateInputDirPage(
    wpSelectDir,
    'Carpeta de datos (docentes.db)',
    '¿Dónde está guardada la base de docentes que va a usar esta PC?',
    'Si varias PCs de Secretaría comparten la misma base, pegá acá la carpeta compartida de red (ej.: \\SERVIDOR\...\BaseDocentes).' + #13#10 +
    'Consejo: pegar la ruta directo con Ctrl+V es instantáneo (el botón Examinar puede demorar unos segundos si hay unidades de red).' + #13#10 +
    'Tus datos actuales nunca se borran ni se pisan.',
    False,
    'BaseDocentes'
  );
  PaginaDatos.Add('Carpeta de datos compartida o local (pegá la ruta o usá Examinar):');

  Previa := LeerUbicacionPrevia();
  if Previa <> '' then
    PaginaDatos.Values[0] := Previa
  else
    PaginaDatos.Values[0] := ExpandConstant('{userdocs}\BaseDocentes');

  LblEstadoBase := TNewStaticText.Create(PaginaDatos);
  LblEstadoBase.Parent := PaginaDatos.Surface;
  LblEstadoBase.Left := PaginaDatos.Edits[0].Left;
  LblEstadoBase.Top := PaginaDatos.Edits[0].Top + PaginaDatos.Edits[0].Height + 10;
  LblEstadoBase.Width := PaginaDatos.SurfaceWidth - LblEstadoBase.Left;
  LblEstadoBase.WordWrap := True;
  LblEstadoBase.AutoSize := True;
  PaginaDatos.Edits[0].OnChange := @ActualizarEstadoBase;
  ActualizarEstadoBase(nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = PaginaDatos.ID then
  begin
    if Trim(PaginaDatos.Values[0]) = '' then
    begin
      MsgBox('Elegí o escribí la carpeta donde se guarda docentes.db.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  RutaDatos, RutaTxt: String;
begin
  if CurStep = ssPostInstall then
  begin
    RutaDatos := Trim(PaginaDatos.Values[0]);
    RutaTxt := ExpandConstant('{app}\ubicacion.txt');
    if RutaDatos <> '' then
      SaveStringToFile(RutaTxt, Utf8Encode(RutaDatos + #13#10), False);
  end;
end;
