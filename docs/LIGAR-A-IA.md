# Ligar o GDTech BoardView MCP a um assistente de IA

Esta edição do GDTech BoardView traz uma **ponte** e um **servidor MCP**: um assistente de IA (Claude, OpenCode e
outros) abre o programa, vê a placa que carregaste e o que tens selecionado, e acompanha a reparação contigo —
segue alimentações, monta a lista do caçar curto, lê o esquema em PDF, aponta peças na tua janela e guarda notas.

Tudo corre na tua máquina: a ponte é um canal local, só do teu utilizador. O que o assistente lê (nomes de
componentes e redes, texto e imagens do esquema) segue para o serviço de IA que estiveres a usar, como qualquer
outra coisa que lhe mostres.

## O que precisas

- Windows: instala com o `GDTech_BoardView_MCP_Setup_<versão>.exe`. Ficam na mesma pasta o programa
  (`GDTech_BoardView.exe`) e o servidor MCP (`GDTech_BoardView_MCP.exe`). Convive com o GDTech BoardView original.
- Um assistente que aceite servidores MCP **locais** (por stdio). Os que só aceitam servidores remotos não servem.

O caminho habitual do servidor, que aparece nos exemplos abaixo, é:

```
C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe
```

Se instalaste «só para mim», está em `%LOCALAPPDATA%\Programs\GDTech BoardView MCP`. Para não errar no caminho,
abre **Menu Iniciar → GDTech BoardView MCP → Ligar a um assistente de IA**: mostra estes mesmos exemplos já com o
caminho certo da tua máquina, prontos a copiar.

## O mais simples: o programa liga-se sozinho

No GDTech BoardView MCP, abre **Ferramentas → Ligar a assistente de IA...**. O programa procura o Claude Desktop,
o Claude Code, o OpenCode e o ChatGPT para computador (Codex) neste computador, liga-se a todos os que encontrar e diz o que fez. Se não houver
nenhum, avisa que é preciso instalar um deles. O instalador do Windows faz o mesmo no fim da instalação (opção
«Ligar aos assistentes de IA instalados», que vem marcada).

Depois fecha o assistente por completo, abre-o de novo e pede-lhe «abre o boardview».

O que ele altera, para saberes: acrescenta a entrada `boardview` à configuração de cada assistente
(`claude_desktop_config.json` no Claude Desktop, `~/.claude.json` no Claude Code, `opencode.json` global no
OpenCode, `~/.codex/config.toml` no ChatGPT/Codex) e não mexe no resto. Antes de alterar um ficheiro guarda uma cópia ao lado, com o nome a acabar em
`.antes-boardview.bak`. Ao desinstalar, tira as entradas que criou.

Se preferires fazer à mão, ou usas outro assistente, seguem as instruções de cada um.

## Claude Code

Um comando, que fica a valer para todos os projetos:

```
claude mcp add --transport stdio --scope user boardview -- "C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe"
```

Confirma com `claude mcp list` (deve dizer «Connected») ou, dentro do Claude Code, com `/mcp`.

Para ficar só num projeto e seguir com ele no git, usa antes um `.mcp.json` na raiz do projeto:

```json
{
  "mcpServers": {
    "boardview": {
      "command": "C:\\Program Files\\GDTech BoardView MCP\\GDTech_BoardView_MCP.exe",
      "args": []
    }
  }
}
```

## OpenCode

Um comando (sem `--global` fica só no projeto atual):

```
opencode mcp add --global boardview -- "C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe"
```

Ou à mão, no `opencode.json` do projeto ou no global (`~/.config/opencode/opencode.json`):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "boardview": {
        "type": "local",
        "command": ["C:\\Program Files\\GDTech BoardView MCP\\GDTech_BoardView_MCP.exe"]
      }
    }
  }
}
```

Confirma com `opencode mcp list`.

## Claude Desktop

Definições → Programador → Editar configuração (`claude_desktop_config.json`), e reinicia a aplicação por completo:

```json
{
  "mcpServers": {
    "boardview": {
      "command": "C:\\Program Files\\GDTech BoardView MCP\\GDTech_BoardView_MCP.exe",
      "args": []
    }
  }
}
```

## ChatGPT para computador e Codex

A aplicação ChatGPT do computador, o Codex CLI e a extensão do Codex partilham o ficheiro `~/.codex/config.toml`
(no Windows, `C:\Users\<tu>\.codex\config.toml`). Acrescenta-lhe:

```toml
[mcp_servers.boardview]
command = 'C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe'
args = []
```

Ou, com o Codex CLI: `codex mcp add boardview -- "C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe"`.

As ferramentas ficam disponíveis no trabalho local dessa aplicação (o Codex). **O ChatGPT do navegador
(chatgpt.com) não serve:** só aceita servidores MCP remotos, por um endereço HTTPS, e não lê este ficheiro.

## Outros assistentes

Qualquer cliente MCP com servidores por stdio serve: o comando é o `GDTech_BoardView_MCP.exe`, sem argumentos.

## A partir do código (Windows ou Linux)

Sem instalador, o servidor é um script só com a biblioteca padrão do Python (3.9 ou mais recente):

```
python mcp/servidor.py            # servidor MCP (é isto que o assistente chama)
python mcp/servidor.py config     # mostra os exemplos acima com os caminhos desta máquina
```

Ele procura o programa por esta ordem: a variável `GDBOARD_EXE` (por exemplo o AppImage no Linux), um
`GDTech_BoardView*.exe` ou `.AppImage` na mesma pasta, e por fim o código (`gdtech_boardview.py`, com o Python
de `.venv` se existir).

## Experimentar

1. Reinicia o assistente depois de o ligares.
2. Pede-lhe: **«abre o boardview»**. A janela abre; carrega a placa (Arquivo → Abrir, ou arrasta o ficheiro).
3. Se tiveres o esquema em PDF, abre-o com F4 ou diz ao assistente onde está o ficheiro.
4. Fala com ele como com um colega de bancada, por exemplo:
   - «a placa não liga e tenho curto na NVVDD; por onde começo a medir?»
   - «o que é o U7 e o que lhe chega?»
   - «mostra-me no esquema onde está o controlador PWM»
   - «medi o C412 e está bom; aponta isso e diz-me o seguinte»

## Se não funcionar

- **«O GDTech BoardView não está aberto»** — pede «abre o boardview» primeiro.
- **O assistente não mostra as ferramentas `boardview_*`** — reinicia o assistente por completo (no Claude
  Desktop, sair pelo ícone junto ao relógio, não só fechar a janela). Se continuar, repete Ferramentas → Ligar a
  assistente de IA, ou confirma o caminho do `.exe` na configuração.
- **«Ligar a assistente de IA» diz que não encontrou nenhum** — instala o Claude Desktop, o Claude Code, o
  OpenCode ou o ChatGPT para computador, abre-o uma vez e repete.
- **«Abri o BoardView mas a ponte não respondeu»** — está a abrir outro programa que não esta edição. Indica o
  certo na variável de ambiente `GDBOARD_EXE`.
- **Desligar a ponte** — abre o programa com a variável `GDBOARD_PONTE=0`.
