"""Servidor MCP do GDTech BoardView: põe um assistente de IA a acompanhar a reparação na janela aberta.

Fala MCP por stdio (uma linha JSON por mensagem) com o assistente e, do outro lado, com a ponte do programa
(gdboard/bridge.py) por um canal local. Só usa a biblioteca padrão do Python (3.9+).

    python servidor.py            # servidor MCP (stdio)
    python servidor.py estado     # ensaio à mão: um comando da ponte, argumentos em JSON a seguir

Onde está o programa: variável GDBOARD_EXE; senão um GDTech_BoardView*.exe nesta pasta ou na de cima; senão o
código (gdtech_boardview.py na pasta de cima, com o Python de .venv se existir).
"""
from __future__ import annotations

import glob
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

PIPE = "GDTechBoardView-ponte"
FROZEN = bool(getattr(sys, "frozen", False))          # empacotado (GDTech_BoardView_MCP.exe), ao lado do programa
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
ROOT = os.path.dirname(HERE)
VERSION = "1.1"
WINDOWS = os.name == "nt"


class Failure(Exception):
    pass


# ---------------------------------------------------------------------------------------- ponte
def _exchange(line: bytes) -> bytes:
    if WINDOWS:
        path = "\\\\.\\pipe\\" + PIPE
        for attempt in range(20):
            try:
                with open(path, "r+b", buffering=0) as pipe:
                    pipe.write(line)
                    data = bytearray()
                    while not data.endswith(b"\n"):
                        chunk = pipe.read(65536)
                        if not chunk:
                            break
                        data.extend(chunk)
                    return bytes(data)
            except FileNotFoundError:
                raise ConnectionError("fechado") from None
            except OSError:                      # canal ocupado com outro pedido: esperar a vez
                time.sleep(0.05)
        raise ConnectionError("ocupado")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.connect(os.path.join(tempfile.gettempdir(), PIPE))
        except OSError:
            raise ConnectionError("fechado") from None
        sock.sendall(line)
        data = bytearray()
        while not data.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)


def bridge(cmd, args=None, timeout=20.0):
    """Um pedido à ponte. Levanta ConnectionError se o programa não estiver aberto e Failure se recusar."""
    line = json.dumps({"id": 1, "cmd": cmd, "args": args or {}}, ensure_ascii=False).encode("utf-8") + b"\n"
    box = {}

    def run():
        try:
            box["data"] = _exchange(line)
        except Exception as exc:  # noqa
            box["error"] = exc
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise Failure("O BoardView não respondeu a tempo.")
    if "error" in box:
        raise box["error"]
    try:
        reply = json.loads(box["data"].decode("utf-8"))
    except ValueError:
        raise Failure("Resposta ilegível do BoardView.") from None
    if not reply.get("ok"):
        raise Failure(str(reply.get("error") or "O BoardView recusou o pedido."))
    return reply.get("result")


def running():
    try:
        bridge("estado", timeout=5)
        return True
    except (ConnectionError, Failure):
        return False


def program():
    """Linha de comando que abre o programa, ou None."""
    exe = os.environ.get("GDBOARD_EXE", "")
    if exe and os.path.isfile(exe):
        return [exe]
    for folder in (HERE, ROOT, os.path.join(ROOT, "dist")):
        found = sorted(p for p in glob.glob(os.path.join(folder, "GDTech_BoardView*")) if os.path.isfile(p)
                       and p.lower().endswith((".exe", ".appimage"))
                       and not any(word in os.path.basename(p).lower() for word in ("setup", "_mcp")))
        if found:
            return [found[-1]]
    script = os.path.join(ROOT, "gdtech_boardview.py")
    if os.path.isfile(script):
        names = ("Scripts/pythonw.exe", "Scripts/python.exe") if WINDOWS else ("bin/python",)
        python = next((p for p in (os.path.join(ROOT, ".venv", n) for n in names) if os.path.isfile(p)), sys.executable)
        return [python, script]
    return None


def launch(path=""):
    command = program()
    if command is None:
        raise Failure("Não encontro o GDTech BoardView. Indica o executável na variável GDBOARD_EXE.")
    env = dict(os.environ)
    env.pop("GDBOARD_PONTE", None)
    shared = os.path.join(os.path.dirname(ROOT), "_Runtime", "site-packages")
    if command[0] == sys.executable and os.path.isdir(shared):   # instalado como ferramenta da MeisterCode: o PySide6 está no ambiente partilhado
        env["PYTHONPATH"] = os.pathsep.join(p for p in (shared, env.get("PYTHONPATH", "")) if p)
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, cwd=os.path.dirname(command[-1]))
    line = command + ([path] if path else [])
    if WINDOWS:
        detached = 0x00000008 | 0x00000200            # sem consola, grupo próprio: sobrevive a este processo
        try:
            subprocess.Popen(line, creationflags=detached | 0x01000000, **options)     # fora do job de quem nos lançou
        except OSError:                               # o job não deixa sair: lança dentro dele
            subprocess.Popen(line, creationflags=detached, **options)
    else:
        subprocess.Popen(line, start_new_session=True, **options)
    deadline = time.time() + 40
    while time.time() < deadline:
        time.sleep(0.4)
        if running():
            return
    raise Failure("Abri o BoardView mas a ponte não respondeu. A versão instalada pode não ter a ponte (precisa da cópia com gdboard/bridge.py).")


def open_viewer(args):
    path = str(args.get("ficheiro") or "").strip()
    if path and not os.path.isfile(path):
        raise Failure(f"Não encontro o ficheiro {path}.")
    started = False
    if not running():
        launch(path)
        started = True
    elif path:
        bridge("abrir", {"ficheiro": path})
    bridge("janela")
    if path:
        deadline = time.time() + 30
        while time.time() < deadline:                 # a placa carrega em segundo plano
            state = bridge("estado")
            board = state.get("placa")
            if board and os.path.normcase(os.path.abspath(board["ficheiro"])) == os.path.normcase(os.path.abspath(path)):
                break
            time.sleep(0.3)
    state = bridge("estado")
    state["aberto_agora"] = started
    if not state.get("placa"):
        state["a_seguir"] = "O programa está aberto sem placa. Pede ao utilizador para abrir o boardview (Arquivo → Abrir ou arrastar o ficheiro) e chama boardview_estado."
    return state


# ---------------------------------------------------------------------------------------- ferramentas
S, I, B_ = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def _tool(name, cmd, description, properties=None, required=None):
    return {"name": name, "cmd": cmd, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": required or []}}


TOOLS = [
    _tool("boardview_abrir", None, "Abre o GDTech BoardView (visualizador de boardview para reparação de placas) na máquina do utilizador, ou traz a janela para a frente. Com «ficheiro», abre esse boardview. Sem ficheiro, o utilizador escolhe a placa na janela. Chamar primeiro.", {"ficheiro": {**S, "description": "Caminho de um boardview (.cad, .brd, .fz, .tvw, .bdv, .cst, .pcb...). Opcional."}}),
    _tool("boardview_estado", "estado", "Que placa está aberta na janela do utilizador, as abas, o lado à vista e o que está selecionado. Usar para saber se o utilizador já carregou a placa."),
    _tool("boardview_selecao", "selecao", "O que o utilizador tem selecionado agora na placa (componente, pino, rede), com o detalhe. Usar quando ele diz «isto», «este pino», «esta rede»."),
    _tool("boardview_resumo", "resumo", "Retrato da placa: contagens, os maiores componentes (GPU, memórias, controladores) e as redes de alimentação com mais pinos. Bom ponto de partida de uma reparação.", {"quantos": I}),
    _tool("boardview_componente", "componente", "Tudo sobre um componente: tipo, valor, encapsulamento, lado, zona da placa, pinos com as redes, nota da reparação.", {"nome": {**S, "description": "Referência, por exemplo U12, C167, L21."}}, ["nome"]),
    _tool("boardview_rede", "rede", "Uma rede: quantos pinos, se é massa, e os componentes ligados a ela (com valor e os pinos que lá estão).", {"nome": {**S, "description": "Nome da rede, por exemplo NVVDD, 3V3, 12V_F."}, "max": I}, ["nome"]),
    _tool("boardview_procurar", "procurar", "Procura componentes e redes: nome ou parte dele, coringas (U5*, C1?2), valor (0.47uF, 10k), encapsulamento (0402, pkg:QFN).", {"texto": S, "max": I}, ["texto"]),
    _tool("boardview_vizinhos", "vizinhos", "Os componentes mais próximos de um componente, no mesmo lado, com direção e distância. Serve para explicar onde ele fica.", {"nome": S, "quantos": I}, ["nome"]),
    _tool("boardview_seguir_rede", "seguir_rede", "Segue uma linha de alimentação através de bobinas, fusíveis, jumpers e resistências de 0 Ω: devolve as redes ligadas e por que componente. Destaca-as na janela. Usar para achar de onde vem uma tensão ou até onde vai um curto.", {"nome": S, "mostrar": B_}, ["nome"]),
    _tool("boardview_curto", "curto", "Caçar curto: os condensadores de uma rede (e das redes ligadas por componentes de passagem) pela ordem em que convém medi-los, com zona da placa e quais já foram verificados. Marca-os na janela (amarelo por medir, verde verificado). Vem em páginas: usar «a_partir_de» para continuar.", {"nome": S, "a_partir_de": I, "max": I, "so_por_verificar": B_, "seguir": {**B_, "description": "Incluir as redes ligadas por bobinas e resistências de 0 Ω (por omissão sim)."}, "mostrar": B_}, ["nome"]),
    _tool("boardview_mostrar", "mostrar", "Aponta na janela do utilizador: seleciona e centra um componente, um pino (U12.3) ou uma rede. Vira a placa se estiver do outro lado. Usar sempre que falares de uma peça concreta, para ele a ver.", {"componente": S, "pino": {**S, "description": "componente.pino, por exemplo U12.3"}, "rede": S, "zoom": B_}),
    _tool("boardview_marcar", "marcar", "Pinta um grupo de componentes na janela (suspeitos, por medir...) e enquadra-os. Lista vazia limpa as marcas.", {"componentes": {"type": "array", "items": S}, "cor": {**S, "enum": ["amarelo", "vermelho", "verde", "azul", "roxo"]}, "enquadrar": B_}, ["componentes"]),
    _tool("boardview_limpar", "limpar", "Tira a seleção, as marcas e as redes destacadas da janela."),
    _tool("boardview_lado", "lado", "Mostra o lado de cima, o de baixo, ou vira a placa.", {"lado": {**S, "enum": ["cima", "baixo", "virar"]}}),
    _tool("boardview_notas", "notas", "As notas desta reparação (por componente: Trocado, Suspeito, Verificar, OK, Nota) e os componentes já verificados. Ficam guardadas com a placa."),
    _tool("boardview_nota", "nota", "Escreve ou apaga a nota de um componente (fica guardada e aparece na placa). Registar o que o utilizador mediu ou trocou.", {"componente": S, "etiqueta": {**S, "enum": ["Trocado", "Suspeito", "Verificar", "OK", "Nota"]}, "texto": S, "apagar": B_}, ["componente"]),
    _tool("boardview_verificado", "verificado", "Marca (ou desmarca) um componente como já medido no caçar curto.", {"componente": S, "sim": B_}, ["componente"]),
    _tool("boardview_comparar", "comparar", "Diferenças entre a placa à vista e outro boardview (outra revisão da mesma placa).", {"ficheiro": S, "max": I}, ["ficheiro"]),
    _tool("boardview_esquema", "esquema", "O esquema elétrico (PDF) da placa à vista: ficheiro e número de páginas. Com «ficheiro» liga um PDF à placa; «mostrar» abre a janela do esquema ao utilizador; «pagina» salta para essa página. Chamar antes das outras ferramentas do esquema.", {"ficheiro": {**S, "description": "Caminho do PDF do esquema. Opcional."}, "mostrar": B_, "pagina": I}),
    _tool("boardview_esquema_procurar", "esquema_procurar", "Procura um componente (U7), uma rede (NVVDD) ou qualquer texto no esquema: em que páginas aparece, quantas vezes e as linhas de texto. Salta para a primeira ocorrência na janela do esquema do utilizador.", {"texto": S, "max": I, "mostrar": B_}, ["texto"]),
    _tool("boardview_esquema_pagina", "esquema_pagina", "O texto de uma página do esquema (referências, valores, nomes de sinais, notas) e os componentes e redes da placa que lá aparecem. Texto longo vem em partes: continuar com «a_partir_de».", {"pagina": I, "a_partir_de": I, "max": I}, ["pagina"]),
    _tool("boardview_esquema_imagem", "esquema_imagem", "Imagem de uma página do esquema, para ver o desenho do circuito. Sem «em_torno_de» vem a página inteira (boa para a visão geral); com «em_torno_de» (um componente ou rede) vem um recorte ampliado centrado nesse texto, onde se leem valores e ligações. «zoom» maior que 1 aproxima.", {"pagina": I, "em_torno_de": S, "zoom": {"type": "number"}, "ocorrencia": I}, ["pagina"]),
    _tool("boardview_aba", "aba", "Muda para outra aba (outra placa aberta); o número vem de boardview_estado.", {"aba": I}, ["aba"]),
]
BY_NAME = {tool["name"]: tool for tool in TOOLS}
CLOSED = "O GDTech BoardView não está aberto. Chama boardview_abrir primeiro."


def call(name, arguments):
    tool = BY_NAME.get(name)
    if tool is None:
        raise Failure(f"Ferramenta desconhecida: {name}.")
    if not isinstance(arguments, dict):
        arguments = {}
    try:
        return open_viewer(arguments) if tool["cmd"] is None else bridge(tool["cmd"], arguments)
    except ConnectionError:
        raise Failure(CLOSED) from None


# ---------------------------------------------------------------------------------------- MCP
def definitions():
    return [{k: v for k, v in tool.items() if k != "cmd"} for tool in TOOLS]


def answer(method, params):
    info = {"name": "gdtech-boardview", "version": VERSION}
    if method == "initialize":
        wanted = str((params or {}).get("protocolVersion") or "")
        known = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        return {"protocolVersion": wanted if wanted in known else known[0], "capabilities": {"tools": {}}, "serverInfo": info}
    if method == "server/discover":
        return {"resultType": "complete", "supportedVersions": ["2026-07-28", "2025-11-25"], "capabilities": {"tools": {}},
                "_meta": {"io.modelcontextprotocol/serverInfo": info}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": definitions()}
    if method == "tools/call":
        try:
            result = call((params or {}).get("name"), (params or {}).get("arguments") or {})
            content = []
            if isinstance(result, dict) and "imagem_png" in result:       # a imagem vai como imagem, não como texto
                content.append({"type": "image", "data": result.pop("imagem_png"), "mimeType": "image/png"})
            content.insert(0, {"type": "text", "text": json.dumps(result, ensure_ascii=False)})
            return {"content": content, "isError": False}
        except Failure as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        except Exception as exc:  # noqa
            return {"content": [{"type": "text", "text": f"Erro: {type(exc).__name__}: {exc}"}], "isError": True}
    raise KeyError(method)


def serve():
    stdin = open(sys.stdin.fileno(), "r", encoding="utf-8", newline="\n", closefd=False)
    stdout = open(sys.stdout.fileno(), "w", encoding="utf-8", newline="\n", closefd=False)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict) or "id" not in message:
            continue                                  # notificações não têm resposta
        try:
            reply = {"jsonrpc": "2.0", "id": message["id"], "result": answer(message.get("method"), message.get("params"))}
        except KeyError:
            reply = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Método desconhecido."}}
        stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
        stdout.flush()


def own_command():
    """Como um cliente MCP deve chamar este servidor nesta máquina."""
    return [sys.executable] if FROZEN else [sys.executable, "-u", os.path.abspath(__file__)]


def config_text():
    """Instruções prontas a copiar para ligar o servidor aos assistentes mais comuns."""
    command = own_command()
    quoted = " ".join('"%s"' % part if " " in part else part for part in command)
    desktop = json.dumps({"mcpServers": {"boardview": {"command": command[0], "args": command[1:]}}}, indent=2, ensure_ascii=False)
    opencode = json.dumps({"$schema": "https://opencode.ai/config.json",
                           "mcp": {"servers": {"boardview": {"type": "local", "command": command}}}}, indent=2, ensure_ascii=False)
    lit = lambda v: "'" + v + "'" if "'" not in v else json.dumps(v, ensure_ascii=False)  # noqa: E731
    codex = "[mcp_servers.boardview]\ncommand = %s\nargs = [%s]\n" % (lit(command[0]), ", ".join(lit(p) for p in command[1:]))
    return f"""GDTech BoardView — servidor MCP {VERSION} ({len(TOOLS)} ferramentas)

Este programa liga um assistente de IA ao GDTech BoardView. Não se usa sozinho: é o assistente que o chama.

O mais simples: no GDTech BoardView, menu Ferramentas → «Ligar a assistente de IA...». Ele encontra o
Claude Desktop, o Claude Code, o OpenCode e o ChatGPT/Codex instalados e liga-se sozinho. À mão, é assim:

Claude Code (um comando, vale para todos os projetos):
  claude mcp add --transport stdio --scope user boardview -- {quoted}
  (confirmar com: claude mcp list)

Claude Desktop (Definições > Programador > Editar configuração) e qualquer cliente com «mcpServers»:
{desktop}

OpenCode (um comando; sem --global fica só no projeto atual):
  opencode mcp add --global boardview -- {quoted}
ou à mão, no opencode.json do projeto ou no global (~/.config/opencode/opencode.json):
{opencode}

ChatGPT para computador / Codex (acrescentar ao ~/.codex/config.toml):
{codex}
Depois de ligar, reinicia o assistente e pede-lhe: «abre o boardview».
"""


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].lstrip("-") in ("config", "ajuda", "help", "h"):
        sys.stdout.buffer.write(config_text().encode("utf-8"))
    elif len(sys.argv) == 1 and sys.stdin is not None and sys.stdin.isatty():   # aberto com dois cliques, não por um assistente
        sys.stdout.buffer.write(config_text().encode(sys.stdout.encoding or "utf-8", "replace"))
        if FROZEN:
            input("\nEnter para fechar...")
    elif len(sys.argv) > 1:
        try:
            arguments = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
            output = call("boardview_" + sys.argv[1], arguments)
            sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
        except Failure as exc:
            sys.exit(str(exc))
    else:
        serve()
