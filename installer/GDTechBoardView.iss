; Instalador do GDTech BoardView MCP (Inno Setup 6) — gerado pelo build_installer.bat
; Edição com ponte para assistentes de IA. Tem identidade própria (AppId, pasta, tipo de ficheiro): instala-se ao lado
; do GDTech BoardView original sem lhe mexer.
; Não precisa de administrador: instala só para o usuário (ou para todos, se escolher).

#ifndef MyAppVersion
  #define MyAppVersion "0.0"
#endif
#define MyAppName "GDTech BoardView MCP"
#define MyMcpExe "GDTech_BoardView_MCP.exe"
#define MyAppExe "GDTech_BoardView.exe"
#define MyProgId "GDTechBoardViewMCP.Boardview"

[Setup]
AppId={{B3E19C54-2A7F-4D61-9C0B-7E4A51F8D2C6}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=thornet2004 (base: GDTech Informática)
AppPublisherURL=https://github.com/thornet2004/gdtech-boardview-mcp
DefaultDirName={autopf}\GDTech BoardView MCP
DefaultGroupName=GDTech BoardView MCP
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=GDTech_BoardView_MCP_Setup_{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
ChangesAssociations=yes
UninstallDisplayIcon={app}\{#MyAppExe}
SetupIconFile=..\gdtech_boardview.ico

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"
Name: "ligaria"; Description: "Ligar aos assistentes de IA instalados (Claude Desktop, Claude Code, OpenCode)"; GroupDescription: "Assistente de IA:"
Name: "assoc"; Description: "Abrir boardviews (.tvw, .fz, .bdv, .bvr, .cae, .cst, .bv…) com o GDTech BoardView MCP"; GroupDescription: "Arquivos:"; Flags: unchecked
Name: "openwith"; Description: "Mostrar no ""Abrir com"" também para .brd, .cad, .pcb, .asc (sem trocar o programa padrão)"; GroupDescription: "Arquivos:"

[Files]
Source: "..\dist\{#MyAppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\{#MyMcpExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\LIGAR-A-IA.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\Ligar a um assistente de IA (instruções)"; Filename: "{app}\{#MyMcpExe}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; tipo de arquivo
Root: HKA; Subkey: "Software\Classes\{#MyProgId}"; ValueType: string; ValueData: "Boardview"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\DefaultIcon"; ValueType: string; ValueData: "{app}\{#MyAppExe},0"
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#MyAppExe}"" ""%1"""
; programa padrão (formatos que só boardview usa)
#define Assoc(Ext) 'Root: HKA; Subkey: "Software\Classes\' + Ext + '"; ValueType: string; ValueName: ""; ValueData: "' + MyProgId + '"; Flags: uninsdeletevalue; Tasks: assoc' + NewLine + 'Root: HKA; Subkey: "Software\Classes\' + Ext + '\OpenWithProgids"; ValueType: string; ValueName: "' + MyProgId + '"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc'
#emit Assoc(".tvw")
#emit Assoc(".fz")
#emit Assoc(".bdv")
#emit Assoc(".bvr")
#emit Assoc(".cae")
#emit Assoc(".cst")
#emit Assoc(".bv")
#emit Assoc(".faz")
#emit Assoc(".f2b")
#emit Assoc(".gr")
#emit Assoc(".a3p")
#emit Assoc(".nbv")
; só no "Abrir com" (essas extensões também são de outros programas)
#define OpenWith(Ext) 'Root: HKA; Subkey: "Software\Classes\' + Ext + '\OpenWithProgids"; ValueType: string; ValueName: "' + MyProgId + '"; ValueData: ""; Flags: uninsdeletevalue; Tasks: openwith'
#emit OpenWith(".brd")
#emit OpenWith(".cad")
#emit OpenWith(".pcb")
#emit OpenWith(".asc")

[Run]
; regista o servidor MCP nos assistentes que encontrar e mostra o que fez (na conta de quem instala, não na do administrador)
Filename: "{app}\{#MyAppExe}"; Parameters: "--ligar-ia"; StatusMsg: "A ligar aos assistentes de IA..."; Tasks: ligaria; Flags: runasoriginaluser skipifsilent
; abre o programa no fim da instalação
Filename: "{app}\{#MyAppExe}"; Description: "Abrir o GDTech BoardView MCP"; Flags: nowait postinstall

[UninstallRun]
; tira o servidor dos assistentes (só as entradas que apontam para esta instalação)
Filename: "{app}\{#MyAppExe}"; Parameters: "--desligar-ia"; RunOnceId: "DesligarIA"; Flags: skipifdoesntexist
