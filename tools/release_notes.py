"""Imprime as notas do release do GitHub: o que é, os downloads e como ligar a um assistente de IA."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from get_version import version  # noqa: E402

ver = version()
exe = r"C:\Program Files\GDTech BoardView MCP\GDTech_BoardView_MCP.exe"
json_exe = exe.replace("\\", "\\\\")
print(f"""GDTech BoardView MCP {ver}

O GDTech BoardView (visualizador de boardviews para reparação de placas) com uma ponte para assistentes de IA.
O assistente abre o programa, vê a placa e o que tens selecionado, segue alimentações, monta a lista do caçar
curto, lê o esquema em PDF, aponta peças na tua janela e guarda notas da reparação. São 23 ferramentas MCP.

Baseado no [GDTech BoardView](https://github.com/GDTechinfo/gdtech-boardview) de GDTech Informática (licença MIT).
Instala-se ao lado do original, sem lhe mexer.

### Downloads

| Arquivo | Para quem |
|---|---|
| `GDTech_BoardView_MCP_Setup_*.exe` | **Windows** — instalador: o programa e o servidor MCP na mesma pasta |
| `GDTech_BoardView_MCP_*_portatil.zip` | Windows — sem instalar: extrai os dois `.exe` para a mesma pasta |
| `GDTech_BoardView-*-x86_64.AppImage` | **Linux** — o programa; o servidor MCP corre do código (ver abaixo) |
| `GDTech_BoardView_*.zip` | Windows e Linux — instala com um Python próprio e traz o código, o servidor MCP e o manual |

### Como se integra com a IA

**1. Precisas de um destes quatro assistentes instalado no computador** (basta um):

| Assistente | Onde arranjar |
|---|---|
| Claude Desktop | https://claude.ai/download |
| Claude Code | https://code.claude.com |
| OpenCode | https://opencode.ai |
| ChatGPT para computador (Codex) | https://chatgpt.com/codex |

O ChatGPT do navegador (chatgpt.com) não serve: só aceita servidores remotos.

**2. Instala o GDTech BoardView MCP** com o `GDTech_BoardView_MCP_Setup_*.exe`. No fim, com a opção «Ligar aos
assistentes de IA instalados» marcada (vem assim), o instalador procura os quatro e liga-se sozinho a todos os
que encontrar. Mostra uma janela a dizer a quais se ligou.

**3. Fecha o assistente por completo e abre-o de novo**, para ele ver as ferramentas novas.

**4. Pede-lhe «abre o boardview»**, carrega a placa na janela e conversa com ele sobre a reparação.

**Ainda não tens nenhum assistente, ou instalaste um mais tarde?** Não faz mal: instala o programa na mesma e
usa-o como um boardview normal. Quando tiveres o assistente instalado, abre o GDTech BoardView MCP e vai a
**Ferramentas → Ligar a assistente de IA...** — faz a mesma ligação a qualquer momento, e podes repetir sempre
que instalares outro. Se não encontrar nenhum, avisa que é preciso instalar um dos quatro.

**O que a ligação altera:** acrescenta uma entrada chamada `boardview` à configuração de cada assistente e não
mexe em mais nada. Antes de alterar um ficheiro guarda uma cópia ao lado (termina em `.antes-boardview.bak`).
Ao desinstalar o programa, as entradas são retiradas.

### Ligar à mão (opcional)

Só é preciso se a ligação automática falhar, se usares a versão portátil, ou com outro assistente que aceite
servidores MCP locais. O servidor é o `GDTech_BoardView_MCP.exe`, na pasta do programa.

**Claude Code**

```
claude mcp add --transport stdio --scope user boardview -- "{exe}"
```

Confirma com `claude mcp list` ou, dentro do Claude Code, com `/mcp`.

**OpenCode**

```
opencode mcp add --global boardview -- "{exe}"
```

Ou no `opencode.json`:

```json
{{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {{
    "servers": {{
      "boardview": {{ "type": "local", "command": ["{json_exe}"] }}
    }}
  }}
}}
```

**Claude Desktop**

Definições → Programador → Editar configuração, e reiniciar a aplicação:

```json
{{
  "mcpServers": {{
    "boardview": {{ "command": "{json_exe}", "args": [] }}
  }}
}}
```

**ChatGPT para computador / Codex**

No `~/.codex/config.toml` (partilhado pela aplicação ChatGPT do computador, pelo Codex CLI e pela extensão):

```toml
[mcp_servers.boardview]
command = '{exe}'
args = []
```

O ChatGPT do navegador não serve: só aceita servidores MCP remotos.

### O que lhe podes pedir

Fala com ele como com um colega de bancada: «tenho curto na NVVDD, por onde começo?», «o que é o U7?», «mostra-me isto no esquema».

No Menu Iniciar, **GDTech BoardView MCP → Ligar a um assistente de IA** mostra estes exemplos com o caminho certo
da tua máquina. O guia completo, com Linux e resolução de problemas, está em
[docs/LIGAR-A-IA.md](https://github.com/thornet2004/gdtech-boardview-mcp/blob/main/docs/LIGAR-A-IA.md).

Tudo corre na tua máquina; o que o assistente lê da placa e do esquema segue para o serviço de IA que usares.
""")
