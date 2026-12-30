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

### Ligar a um assistente de IA

O instalador liga-se sozinho ao Claude Desktop, ao Claude Code, ao OpenCode e ao ChatGPT para computador (Codex)
que encontrar. A
qualquer momento, no programa: **Ferramentas → Ligar a assistente de IA...**. Depois reinicia o assistente e
pede-lhe «abre o boardview».

À mão, ou noutro assistente, é assim:

### Claude Code

```
claude mcp add --transport stdio --scope user boardview -- "{exe}"
```

Confirma com `claude mcp list` ou, dentro do Claude Code, com `/mcp`.

### OpenCode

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

### Claude Desktop

Definições → Programador → Editar configuração, e reiniciar a aplicação:

```json
{{
  "mcpServers": {{
    "boardview": {{ "command": "{json_exe}", "args": [] }}
  }}
}}
```

### ChatGPT para computador / Codex

No `~/.codex/config.toml` (partilhado pela aplicação ChatGPT do computador, pelo Codex CLI e pela extensão):

```toml
[mcp_servers.boardview]
command = '{exe}'
args = []
```

O ChatGPT do navegador não serve: só aceita servidores MCP remotos.

### Depois de ligar

Pede ao assistente «abre o boardview». Carrega a placa na janela e fala com ele como com um colega
de bancada: «tenho curto na NVVDD, por onde começo?», «o que é o U7?», «mostra-me isto no esquema».

No Menu Iniciar, **GDTech BoardView MCP → Ligar a um assistente de IA** mostra estes exemplos com o caminho certo
da tua máquina. O guia completo, com Linux e resolução de problemas, está em
[docs/LIGAR-A-IA.md](https://github.com/thornet2004/gdtech-boardview-mcp/blob/main/docs/LIGAR-A-IA.md).

Tudo corre na tua máquina; o que o assistente lê da placa e do esquema segue para o serviço de IA que usares.
""")
