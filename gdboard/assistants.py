"""Ligar o servidor MCP aos assistentes de IA instalados (Claude Desktop, Claude Code, OpenCode e ChatGPT/Codex).

Sem Qt: só biblioteca padrão. Procura cada assistente na máquina e regista nele o servidor "boardview":
- Claude Desktop: claude_desktop_config.json (chave mcpServers);
- Claude Code: o comando "claude mcp add"; sem ele, o ~/.claude.json (chave mcpServers);
- OpenCode: o comando "opencode mcp add --global" (o da linha de comandos ou o que vem com o OpenCode Desktop);
- ChatGPT / Codex: o ~/.codex/config.toml (tabela mcp_servers), que a aplicação ChatGPT do computador, o Codex
  CLI e a extensão do Codex partilham. O ChatGPT do navegador só aceita servidores remotos: não é abrangido.

Antes de mexer num ficheiro de configuração guarda uma cópia ao lado (<nome>.antes-boardview.bak, só na primeira
vez). Um ficheiro que não seja JSON válido não é tocado.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys

NAME = "boardview"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOWS = os.name == "nt"
MCP_EXE = "GDTech_BoardView_MCP.exe"
BACKUP = ".antes-boardview.bak"
RESTART = "Feche o assistente por completo e abra de novo para ele ver as ferramentas."
NEEDED = ("Não encontrei nenhum assistente de IA neste computador.\n\n"
          "Para ligar é preciso ter instalado um destes programas:\n"
          "  •  Claude Desktop — https://claude.ai/download\n"
          "  •  Claude Code — https://code.claude.com\n"
          "  •  OpenCode — https://opencode.ai\n"
          "  •  ChatGPT para computador (Codex) — https://chatgpt.com/codex\n\n"
          "Depois de instalar, volte a Ferramentas → Ligar a assistente de IA.")


class Outcome:
    """O que aconteceu com um assistente: state é 'ligado', 'ja' (já estava), 'desligado' ou 'falhou'."""

    def __init__(self, assistant, state, detail=""):
        self.assistant, self.state, self.detail = assistant, state, detail

    @property
    def ok(self):
        return self.state != "falhou"

    def __repr__(self):
        return f"Outcome({self.assistant!r}, {self.state!r}, {self.detail!r})"


# ------------------------------------------------------------------------------------- o servidor
def server_command():
    """Como chamar o servidor MCP desta instalação, ou None se ela não o traz."""
    if getattr(sys, "frozen", False):
        exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), MCP_EXE)
        return [exe] if os.path.isfile(exe) else None
    script = os.path.join(ROOT, "mcp", "servidor.py")
    if not os.path.isfile(script):
        return None
    python = sys.executable
    if WINDOWS and os.path.basename(python).lower() == "pythonw.exe":       # o servidor fala por stdio: precisa de consola
        console = os.path.join(os.path.dirname(python), "python.exe")
        python = console if os.path.isfile(console) else python
    return [python, "-u", script]


# ------------------------------------------------------------------------------------- utilidades
def _home():
    return os.path.expanduser("~")


def _config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config")


def _same(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def _load(path):
    """O JSON do ficheiro ({} se não existe ou está vazio). Levanta ValueError se não for um objeto JSON."""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if not text.strip():
        return {}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("não é um objeto JSON")
    return data


def _save(path, data):
    if os.path.isfile(path) and not os.path.exists(path + BACKUP):
        shutil.copy2(path, path + BACKUP)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp-boardview"
    with open(temp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(temp, path)


def _run(command):
    """Corre um comando de linha de um assistente, sem janela e sem ficar à espera de respostas. (código, texto)"""
    flags = 0x08000000 if WINDOWS else 0                                   # CREATE_NO_WINDOW
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=90, creationflags=flags)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def _last_line(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:200] if lines else ""


def _edit(path, keys, entry, matches):
    """Põe (entry) ou tira (entry None) o servidor em data[keys...][NAME]. Devolve 'ligado', 'ja', 'desligado' ou None.

    Ao tirar, só mexe se a entrada for a desta instalação (matches)."""
    data = _load(path)
    node = data
    for key in keys:
        child = node.get(key)
        if not isinstance(child, dict):
            if entry is None:
                return None
            child = node[key] = {}
        node = child
    current = node.get(NAME)
    if entry is None:
        if not isinstance(current, dict) or not matches(current):
            return None
        del node[NAME]
        _save(path, data)
        return "desligado"
    if isinstance(current, dict) and all(current.get(k) == v for k, v in entry.items()):
        return "ja"
    node[NAME] = entry
    _save(path, data)
    return "ligado"


# ------------------------------------------------------------------------------------- Claude Desktop
def claude_desktop_configs():
    """Os claude_desktop_config.json do Claude Desktop instalado (lista vazia: não está instalado)."""
    folders = []
    if WINDOWS:
        roaming, local = os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")
        if roaming:
            folders.append(os.path.join(roaming, "Claude"))
        if local:                                                           # instalado pela loja / pacote MSIX
            folders += sorted(glob.glob(os.path.join(local, "Claude-Data", "*")))
            folders += sorted(glob.glob(os.path.join(local, "Packages", "Claude_*", "LocalCache", "Roaming", "Claude")))
    elif sys.platform == "darwin":
        folders.append(os.path.join(_home(), "Library", "Application Support", "Claude"))
    else:
        folders.append(os.path.join(_config_home(), "Claude"))
    files = [os.path.join(folder, "claude_desktop_config.json") for folder in folders if os.path.isdir(folder)]
    existing = [path for path in files if os.path.isfile(path)]
    return existing or files


def _desktop(command, connect):
    files = claude_desktop_configs()
    if not files:
        return None
    entry = {"command": command[0], "args": command[1:]} if connect else None
    states, errors = [], []
    for path in files:
        try:
            states.append(_edit(path, ["mcpServers"], entry,
                                lambda cur: _same(cur.get("command", ""), command[0]) and list(cur.get("args") or []) == command[1:]))
        except (OSError, ValueError) as exc:
            errors.append(f"{path}: {exc}")
    return _summary("Claude Desktop", states, errors, connect)


# ------------------------------------------------------------------------------------- Claude Code
def claude_code_cli():
    found = shutil.which("claude")
    if found:
        return found
    for name in ("claude.exe", "claude"):
        path = os.path.join(_home(), ".local", "bin", name)
        if os.path.isfile(path):
            return path
    return None


def _claude_code(command, connect):
    cli, path = claude_code_cli(), os.path.join(_home(), ".claude.json")
    if not cli and not os.path.isfile(path):
        return None

    def matches(cur):
        return _same(cur.get("command", ""), command[0]) and list(cur.get("args") or []) == command[1:]

    try:
        if not connect:
            return _summary("Claude Code", [_edit(path, ["mcpServers"], None, matches)], [], connect)
        current = (_load(path).get("mcpServers") or {}).get(NAME)
        if isinstance(current, dict) and matches(current):
            return Outcome("Claude Code", "ja")
        if cli:
            _run([cli, "mcp", "remove", "--scope", "user", NAME])           # não há "substituir": tira a antiga, se houver
            code, text = _run([cli, "mcp", "add", "--transport", "stdio", "--scope", "user", NAME, "--", *command])
            if code == 0:
                return Outcome("Claude Code", "ligado")
        entry = {"type": "stdio", "command": command[0], "args": command[1:], "env": {}}
        return _summary("Claude Code", [_edit(path, ["mcpServers"], entry, matches)], [], connect)
    except (OSError, ValueError) as exc:
        return Outcome("Claude Code", "falhou", f"{path}: {exc}")


# ------------------------------------------------------------------------------------- OpenCode
def opencode_cli():
    found = shutil.which("opencode")
    if found:
        return found
    places = [os.path.join(_home(), ".opencode", "bin", "opencode.exe" if WINDOWS else "opencode")]
    if WINDOWS and os.environ.get("LOCALAPPDATA"):                          # o OpenCode Desktop traz a sua
        places.append(os.path.join(os.environ["LOCALAPPDATA"], "Programs", "ai.opencode.desktop", "resources", "opencode-cli.exe"))
    return next((path for path in places if os.path.isfile(path)), None)


def opencode_config():
    folder = os.path.join(_config_home(), "opencode")
    return next((p for p in (os.path.join(folder, n) for n in ("opencode.json", "opencode.jsonc")) if os.path.isfile(p)),
                os.path.join(folder, "opencode.json"))


def _opencode(command, connect):
    cli, path = opencode_cli(), opencode_config()
    if not cli and not os.path.isdir(os.path.dirname(path)):
        return None

    def matches(cur):
        return [os.path.normcase(str(part)) for part in cur.get("command") or []] == [os.path.normcase(part) for part in command]

    try:
        data = _load(path)
    except (OSError, ValueError):
        data = None                                                         # com comentários (.jsonc): só o comando sabe mexer
    servers = ((data or {}).get("mcp") or {}).get("servers") if isinstance((data or {}).get("mcp"), dict) else None
    current = servers.get(NAME) if isinstance(servers, dict) else None
    if not connect:
        if data is None:
            return Outcome("OpenCode", "falhou", f"tire à mão a entrada «{NAME}» de {path}")
        try:
            return _summary("OpenCode", [_edit(path, ["mcp", "servers"], None, matches)], [], connect)
        except (OSError, ValueError) as exc:
            return Outcome("OpenCode", "falhou", f"{path}: {exc}")
    if isinstance(current, dict) and matches(current):
        return Outcome("OpenCode", "ja")
    if not cli:
        return Outcome("OpenCode", "falhou", "não encontrei o comando «opencode»; ligue à mão (veja docs/LIGAR-A-IA.md)")
    code, text = _run([cli, "mcp", "add", "--global", NAME, "--", *command])
    if code == 0:
        return Outcome("OpenCode", "ligado")
    return Outcome("OpenCode", "falhou", _last_line(text) or f"o comando saiu com o código {code}")


# ------------------------------------------------------------------------------------- ChatGPT / Codex
def codex_config():
    return os.path.join(os.environ.get("CODEX_HOME") or os.path.join(_home(), ".codex"), "config.toml")


def _toml_string(value):
    return "'" + value + "'" if "'" not in value and "\n" not in value else json.dumps(value, ensure_ascii=False)


def _toml_block(command):
    return (f"[mcp_servers.{NAME}]\ncommand = {_toml_string(command[0])}\n"
            f"args = [{', '.join(_toml_string(part) for part in command[1:])}]\n")


_TOML_BLOCK = re.compile(r"(?ms)^[ \t]*\[mcp_servers\.%s(?:\.[^\]\n]*)?\][^\n]*\n.*?(?=^[ \t]*\[|\Z)" % NAME)


def _toml_check(text):
    """Confirma que o texto continua a ser TOML válido (quando o Python traz o leitor) e devolve a nossa entrada."""
    try:
        import tomllib
    except ImportError:                                                     # Python 3.10: sem leitor, confia no texto
        return None
    return (tomllib.loads(text).get("mcp_servers") or {}).get(NAME)


def _chatgpt(command, connect):
    path, label = codex_config(), "ChatGPT / Codex"
    if not os.path.isdir(os.path.dirname(path)):
        return None
    try:
        text = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8-sig", newline="") as f:
                text = f.read()
        current = _toml_check(text)
        ours = isinstance(current, dict) and _same(current.get("command", ""), command[0]) and list(current.get("args") or []) == command[1:]
        if current is None and _TOML_BLOCK.search(text):                    # sem leitor de TOML: compara o texto
            ours = _toml_block(command).strip() in text.replace("\r\n", "\n")
        if connect and ours:
            return Outcome(label, "ja")
        if not connect and not ours:
            return None
        eol = "\r\n" if "\r\n" in text else "\n"
        rest = _TOML_BLOCK.sub("", text)
        if connect:
            rest = rest.rstrip() + (eol * 2 if rest.strip() else "") + _toml_block(command).replace("\n", eol)
        _toml_check(rest)                                                   # estragaria o ficheiro? então não escreve
        if os.path.isfile(path) and not os.path.exists(path + BACKUP):
            shutil.copy2(path, path + BACKUP)
        temp = path + ".tmp-boardview"
        with open(temp, "w", encoding="utf-8", newline="") as f:
            f.write(rest)
        os.replace(temp, path)
        return Outcome(label, "ligado" if connect else "desligado")
    except (OSError, ValueError) as exc:
        return Outcome(label, "falhou", f"{path}: {exc}")


# ------------------------------------------------------------------------------------- tudo junto
def _summary(assistant, states, errors, connect):
    if errors and not any(states):
        return Outcome(assistant, "falhou", "; ".join(errors))
    for state in ("ligado", "desligado", "ja"):
        if state in states:
            return Outcome(assistant, state, "; ".join(errors))
    return None if not connect else Outcome(assistant, "falhou", "; ".join(errors) or "nada foi alterado")


STEPS = (_desktop, _claude_code, _opencode, _chatgpt)


def connect(command=None):
    """Liga o servidor a todos os assistentes encontrados. Lista de Outcome (vazia: nenhum assistente instalado)."""
    command = command or server_command()
    if not command:
        raise RuntimeError("Esta instalação não traz o servidor MCP (falta o " + MCP_EXE + " ao lado do programa).")
    return [out for out in (step(command, True) for step in STEPS) if out]


def disconnect(command=None):
    """Tira o servidor dos assistentes, só onde a entrada aponta para esta instalação."""
    command = command or server_command() or [os.path.join(os.path.dirname(os.path.abspath(sys.executable)), MCP_EXE)]
    return [out for out in (step(command, False) for step in STEPS) if out]


def report(outcomes):
    """Texto para mostrar à pessoa depois de connect()."""
    if not outcomes:
        return NEEDED
    words = {"ligado": "ligado", "ja": "já estava ligado", "desligado": "desligado", "falhou": "não foi possível ligar"}
    lines = [f"  •  {out.assistant}: {words[out.state]}" + (f" — {out.detail}" if out.detail else "") for out in outcomes]
    text = "Assistentes de IA encontrados neste computador:\n\n" + "\n".join(lines)
    if any(out.state == "ligado" for out in outcomes):
        text += "\n\n" + RESTART + "\nDepois peça-lhe: «abre o boardview»."
    return text


if __name__ == "__main__":                                                  # python -m gdboard.assistants [desligar]
    done = disconnect() if sys.argv[1:2] == ["desligar"] else connect()
    sys.stdout.buffer.write((report(done) + "\n").encode("utf-8"))
