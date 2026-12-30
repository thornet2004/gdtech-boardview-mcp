"""Testes da ponte (gdboard/bridge.py) e do servidor MCP (mcp/servidor.py), sem janela: as consultas correm
sobre as placas de exemplo e os comandos sobre uma janela de faz-de-conta que regista o que lhe pedem."""
import json
import os
import sys
import types

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "mcp"))
from gdboard import bridge as B, parsers  # noqa: E402
from gdboard.board import Board  # noqa: E402
from gdboard.notes import NoteStore  # noqa: E402

SAMPLE = os.path.join(ROOT, "tests", "samples", "plain.brd")


class Canvas:
    def __init__(self, board):
        self.board, self.side, self.dual_view = board, B.TOP, False
        self.sel_part = self.sel_pin = self.sel_net = None
        self.marks, self.group, self.fitted = {}, set(), None

    def select_part(self, pi, zoom=True):
        self.sel_part, self.sel_pin, self.sel_net = int(pi), None, None

    def select_pin(self, i, zoom=False):
        self.sel_pin, self.sel_part, self.sel_net = int(i), None, int(self.board.net[i])

    def select_net(self, ni, zoom=False, keep_pin=None):
        self.sel_net, self.sel_pin = int(ni), keep_pin

    def clear_selection(self):
        self.sel_part = self.sel_pin = self.sel_net = None

    def set_part_marks(self, marks):
        self.marks = dict(marks)

    def set_group_nets(self, nets):
        self.group = set(nets)

    def fit_parts(self, parts):
        self.fitted = list(parts)

    def set_side(self, side):
        self.side = side

    def flip_side(self):
        self.side = B.BOTTOM if self.side == B.TOP else B.TOP


class Window:
    def __init__(self, tmp, board=True):
        self._thread, self.opened = None, []
        home = types.SimpleNamespace(is_home=True, board=None, path="", pdf_path="", notes=None, canvas=None)
        self.docs, self.current = [home], home
        if board:
            b = Board(parsers.load_file(SAMPLE), SAMPLE)
            doc = types.SimpleNamespace(is_home=False, board=b, path=SAMPLE, pdf_path="", notes=NoteStore(str(tmp), SAMPLE), canvas=Canvas(b))
            self.docs.append(doc)
            self.current = doc
        self.tabbar = types.SimpleNamespace(setCurrentIndex=lambda i: setattr(self, "current", self.docs[i]))

    def current_doc(self):
        return self.current

    def set_note(self, name, tag, text=""):
        self.current.notes.set(name, tag, text)

    def remove_note(self, name):
        self.current.notes.remove(name)

    def _notes_changed(self, doc):
        pass

    def open_paths(self, paths):
        self.opened += paths


@pytest.fixture
def bridge(tmp_path):
    return B.Bridge(Window(tmp_path))


def ask(bridge, cmd, **args):
    reply = json.loads(bridge.handle_line(json.dumps({"id": 7, "cmd": cmd, "args": args}).encode()))
    assert reply["id"] == 7
    return reply


def test_queries_on_sample():
    b = Board(parsers.load_file(SAMPLE), SAMPLE)
    t = B.ptypes_of(b)
    o = B.overview(b, t)
    assert o["componentes"] == len(b.parts) and o["maiores_componentes"][0]["nome"] == "U1"
    info = B.part_info(b, t, B.find_part(b, "u1"))
    assert info["tipo"] == "integrado" and len(info["lista_pinos"]) == 8 and "%" in info["zona"]
    net = B.net_info(b, t, B.find_net(b, "vcc"))
    assert net["pinos"] == 3 and {r["nome"] for r in net["componentes"]} == {"U1", "C1", "R1"}
    short = B.short_candidates(b, t, B.find_net(b, "VCC"))
    assert short["total"] == 1 and short["condensadores"][0]["nome"] == "C1" and short["condensadores"][0]["para_massa"]
    assert B.find_pin(b, "U1.6") in b.net_pins[B.find_net(b, "VCC")]
    assert B.search(b, t, "C*")["componentes_total"] == 2
    assert B.neighbours(b, t, B.find_part(b, "U1"))
    json.dumps([o, info, net, short])                    # tudo o que sai tem de ser JSON


def test_state_and_pointing(bridge):
    state = ask(bridge, "estado")["result"]
    assert state["placa"]["componentes"] == 4 and state["abas"][0]["ativa"]
    assert ask(bridge, "mostrar", componente="C1")["result"]["mostrado"] == "C1"
    assert ask(bridge, "selecao")["result"]["detalhe_componente"]["nome"] == "C1"
    assert ask(bridge, "mostrar", pino="U1.6")["result"]["rede"] == "VCC"
    selection = ask(bridge, "selecao")["result"]
    assert selection["pino"] == "U1.6" and selection["detalhe_rede"]["rede"] == "VCC"
    marked = ask(bridge, "marcar", componentes=["C1", "C2", "X9"], cor="vermelho")["result"]
    assert marked == {"marcados": 2, "nao_encontrados": ["X9"]}
    canvas = bridge.w.current.canvas
    assert len(canvas.marks) == 2 and len(canvas.fitted) == 2
    assert ask(bridge, "lado", lado="baixo")["result"]["lado_a_vista"] == "baixo"
    ask(bridge, "curto", nome="VCC")
    assert len(canvas.marks) == 1
    ask(bridge, "limpar")
    assert not canvas.marks and canvas.sel_part is None and canvas.sel_net is None


def test_notes_roundtrip(bridge):
    assert ask(bridge, "nota", componente="c1", etiqueta="suspeito", texto="0,2 Ω")["result"]["etiqueta"] == "Suspeito"
    assert ask(bridge, "verificado", componente="C1")["result"]["verificado"]
    notes = ask(bridge, "notas")["result"]
    assert notes["notas"][0]["texto"] == "0,2 Ω" and notes["verificados"] == ["C1"]
    assert ask(bridge, "componente", nome="C1")["result"]["nota"]["etiqueta"] == "Suspeito"
    short = ask(bridge, "curto", nome="VCC", so_por_verificar=True)["result"]
    assert short["por_verificar"] == 0 and short["condensadores"] == []
    ask(bridge, "nota", componente="C1", apagar=True)
    assert ask(bridge, "notas")["result"]["notas"] == []


def test_refusals(bridge, tmp_path):
    assert "Não há nenhum componente" in ask(bridge, "componente", nome="ZZ1")["error"]
    assert "Não há nenhuma rede" in ask(bridge, "rede", nome="NADA")["error"]
    assert "Comando desconhecido" in ask(bridge, "apagar_tudo")["error"]
    assert "Etiquetas" in ask(bridge, "nota", componente="C1", etiqueta="Inventada")["error"]
    assert "Não encontro" in ask(bridge, "abrir", ficheiro=str(tmp_path / "nao.brd"))["error"]
    assert json.loads(bridge.handle_line(b"isto nao e json"))["ok"] is False
    assert json.loads(bridge.handle_line(b"[1,2]"))["ok"] is False
    empty = B.Bridge(Window(tmp_path, board=False))
    assert "nenhuma placa" in ask(empty, "resumo")["error"]
    assert ask(empty, "estado")["result"]["placa"] is None
    assert ask(bridge, "abrir", ficheiro=SAMPLE)["ok"] and bridge.w.opened == [SAMPLE]


def test_mcp_server_tools_match_bridge(monkeypatch):
    import servidor
    commands = set(B.Bridge(None).commands())
    used = {tool["cmd"] for tool in servidor.TOOLS if tool["cmd"]}
    assert used <= commands, used - commands
    listed = servidor.answer("tools/list", {})["tools"]
    assert len(listed) == len(servidor.TOOLS) and all("cmd" not in t and t["inputSchema"]["type"] == "object" for t in listed)
    assert servidor.answer("initialize", {"protocolVersion": "2025-06-18"})["protocolVersion"] == "2025-06-18"
    assert "2026-07-28" in servidor.answer("server/discover", None)["supportedVersions"]

    def closed(*a, **k):
        raise ConnectionError("fechado")
    monkeypatch.setattr(servidor, "bridge", closed)
    result = servidor.answer("tools/call", {"name": "boardview_estado", "arguments": {}})
    assert result["isError"] and "boardview_abrir" in result["content"][0]["text"]
    assert servidor.answer("tools/call", {"name": "outra", "arguments": {}})["isError"]


# ---------------------------------------------------------------------------------------- esquema (PDF)
MANUAL = os.path.join(ROOT, "docs", "Manual do GDTech BoardView.pdf")


class PdfWindow:
    """Janela do esquema de faz-de-conta: regista o que lhe pedem."""
    def __init__(self):
        self.shown, self.found, self.page, self.visible = "", [], None, False
        self.view = types.SimpleNamespace(go_page=lambda i: setattr(self, "page", i))

    def isVisible(self):
        return self.visible

    def show_doc_pdf(self, path):
        self.shown = path

    def show(self):
        self.visible = True

    def raise_(self):
        pass

    def find(self, term, kind="part"):
        self.found.append((term, kind))


def with_pdf_window(bridge):
    win = PdfWindow()
    bridge.w.pdf_win = None
    bridge.w._schematic_window = lambda: (setattr(bridge.w, "pdf_win", win), win)[1]
    bridge.w._pdf_chosen = lambda path: setattr(bridge.w.current, "pdf_path", path)
    return win


def test_schematic_reads_searches_and_draws():
    pytest.importorskip("pypdfium2")
    import base64
    from gdboard import schematic as S
    doc = S.get(MANUAL)
    assert doc.pages > 5 and S.get(MANUAL) is doc
    found = doc.search("esquema")
    assert found["ocorrencias"] >= found["paginas_com_ocorrencias"] >= 2 and found["paginas"][0]["linhas"]
    assert doc.search("zzzznada")["ocorrencias"] == 0
    assert "nota" in doc.search("esquem")                       # só dentro de outras palavras
    page = doc.page(0, 0, 200, {"GDTECH": "GDTech"}, {})
    assert page["pagina"] == 1 and "GDTech" in page["texto"] and page["componentes"] == ["GDTech"]
    long = doc.page(found["paginas"][0]["pagina"] - 1, 0, 200)
    assert len(long["texto"]) == 200 and long["continua_em"] == 200
    whole = doc.image(1)
    data = base64.b64decode(whole["imagem_png"])
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and max(whole["largura"], whole["altura"]) == S.MAX_SIDE and not whole["recorte"]
    assert len(data) <= S.MAX_IMAGE_BYTES
    crop = doc.image(found["paginas"][0]["pagina"] - 1, around="esquema")
    assert crop["recorte"] and (crop["largura"], crop["altura"]) == S.REGION
    with pytest.raises(S.SchematicError):
        doc.image(0, around="zzzznada")
    with pytest.raises(S.SchematicError):
        doc.page_number(999)


def test_schematic_commands(bridge):
    pytest.importorskip("pypdfium2")
    win = with_pdf_window(bridge)
    assert "a_seguir" in ask(bridge, "esquema")["result"]                       # ainda sem PDF
    assert "não tem esquema" in ask(bridge, "esquema_procurar", texto="x")["error"]
    assert "Não encontro" in ask(bridge, "esquema", ficheiro="nao-existe.pdf")["error"]
    state = ask(bridge, "esquema", ficheiro=MANUAL)["result"]
    assert state["paginas"] > 5 and state["janela_aberta"] and win.shown == os.path.abspath(MANUAL)
    assert ask(bridge, "esquema", pagina=3)["result"]["pagina_a_vista"] == 3 and win.page == 2
    found = ask(bridge, "esquema_procurar", texto="esquema")["result"]
    assert found["mostrado_na_janela"] and win.found == [("esquema", "text")]
    ask(bridge, "esquema_procurar", texto="esquema", mostrar=False)
    assert len(win.found) == 1
    assert ask(bridge, "esquema_pagina", pagina=1)["result"]["componentes"] == []
    assert "páginas" in ask(bridge, "esquema_pagina", pagina=99)["error"]
    assert ask(bridge, "esquema_imagem", pagina=1)["result"]["imagem_png"]
    home = B.Bridge(Window(None, board=False))
    assert "Abre primeiro" in ask(home, "esquema")["error"]


def test_mcp_server_returns_images_as_images(monkeypatch):
    import servidor
    monkeypatch.setattr(servidor, "bridge", lambda cmd, args=None, timeout=20.0: {"pagina": 1, "imagem_png": "QUJD"})
    result = servidor.answer("tools/call", {"name": "boardview_esquema_imagem", "arguments": {"pagina": 1}})
    assert [part["type"] for part in result["content"]] == ["text", "image"]
    assert result["content"][1] == {"type": "image", "data": "QUJD", "mimeType": "image/png"} and "QUJD" not in result["content"][0]["text"]


def test_mcp_server_shows_how_to_connect():
    import servidor
    text = servidor.config_text()
    command = servidor.own_command()
    assert "claude mcp add --transport stdio --scope user boardview -- " in text and "opencode mcp add --global boardview" in text
    blocks = [json.loads(block) for block in ("{" + part.split("\n\n")[0] for part in text.split("\n{")[1:])]
    assert blocks[0]["mcpServers"]["boardview"] == {"command": command[0], "args": command[1:]}
    assert blocks[1]["mcp"]["servers"]["boardview"] == {"type": "local", "command": command}
    assert str(len(servidor.TOOLS)) in text.splitlines()[0]


# ---------------------------------------------------------------------------- ligar aos assistentes
@pytest.fixture
def fake_machine(tmp_path, monkeypatch):
    """Uma máquina de faz-de-conta: pasta pessoal, AppData e PATH vazios, para não tocar na configuração real."""
    from gdboard import assistants
    home = tmp_path / "casa"
    home.mkdir()
    for name, value in (("HOME", home), ("USERPROFILE", home), ("APPDATA", home / "AppData" / "Roaming"),
                        ("LOCALAPPDATA", home / "AppData" / "Local"), ("XDG_CONFIG_HOME", home / ".config"),
                        ("PATH", tmp_path / "vazio")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    monkeypatch.setattr(assistants, "_home", lambda: str(home))
    return home


def _desktop_folder(home):
    from gdboard import assistants
    if assistants.WINDOWS:
        return home / "AppData" / "Roaming" / "Claude"
    return (home / "Library" / "Application Support" / "Claude") if sys.platform == "darwin" else home / ".config" / "Claude"


def test_assistants_none_installed(fake_machine):
    from gdboard import assistants
    assert assistants.connect(["servidor.exe"]) == []
    assert "Claude Desktop" in assistants.report([]) and "OpenCode" in assistants.report([])
    assert not list(fake_machine.rglob("*.json"))                      # não criou nada


def test_assistants_claude_desktop_and_code(fake_machine):
    from gdboard import assistants
    folder = _desktop_folder(fake_machine)
    folder.mkdir(parents=True)
    config = folder / "claude_desktop_config.json"
    config.write_text(json.dumps({"preferences": {"x": 1}, "mcpServers": {"outro": {"command": "o"}}}), encoding="utf-8")
    code = fake_machine / ".claude.json"
    code.write_text(json.dumps({"numStartups": 7}), encoding="utf-8")
    command = [str(fake_machine / "GDTech BoardView MCP" / "GDTech_BoardView_MCP.exe")]

    first = assistants.connect(command)
    assert [(o.assistant, o.state) for o in first] == [("Claude Desktop", "ligado"), ("Claude Code", "ligado")]
    data = json.loads(config.read_text(encoding="utf-8"))
    assert data["preferences"] == {"x": 1} and data["mcpServers"]["outro"] == {"command": "o"}     # o resto fica
    assert data["mcpServers"]["boardview"] == {"command": command[0], "args": []}
    assert json.loads((folder / "claude_desktop_config.json.antes-boardview.bak").read_text(encoding="utf-8"))["mcpServers"] == {"outro": {"command": "o"}}
    data = json.loads(code.read_text(encoding="utf-8"))
    assert data["numStartups"] == 7 and data["mcpServers"]["boardview"]["command"] == command[0]
    assert "abra de novo" in assistants.report(first)

    assert [o.state for o in assistants.connect(command)] == ["ja", "ja"]
    # outra instalação não desliga a nossa entrada; a nossa desliga e deixa o resto
    assert assistants.disconnect(["outra.exe"]) == []
    assert [o.state for o in assistants.disconnect(command)] == ["desligado", "desligado"]
    assert json.loads(config.read_text(encoding="utf-8"))["mcpServers"] == {"outro": {"command": "o"}}
    assert json.loads(code.read_text(encoding="utf-8")) == {"numStartups": 7, "mcpServers": {}}


def test_assistants_leave_broken_config_alone(fake_machine):
    from gdboard import assistants
    folder = _desktop_folder(fake_machine)
    folder.mkdir(parents=True)
    config = folder / "claude_desktop_config.json"
    config.write_text("{ isto não é JSON", encoding="utf-8")
    out = assistants.connect(["servidor.exe"])
    assert [(o.assistant, o.state) for o in out] == [("Claude Desktop", "falhou")]
    assert config.read_text(encoding="utf-8") == "{ isto não é JSON"
    assert "não foi possível" in assistants.report(out)


def test_assistants_opencode(fake_machine, monkeypatch):
    from gdboard import assistants
    folder = fake_machine / ".config" / "opencode"
    folder.mkdir(parents=True)
    config = folder / "opencode.json"
    config.write_text(json.dumps({"provider": {"p": 1}}), encoding="utf-8")
    command = [str(fake_machine / "GDTech_BoardView_MCP.exe")]
    # instalado mas sem o comando: não adivinha o formato, diz para ligar à mão
    assert [(o.assistant, o.state) for o in assistants.connect(command)] == [("OpenCode", "falhou")]
    calls = []

    def run(cmd):
        calls.append(cmd)
        config.write_text(json.dumps({"provider": {"p": 1}, "mcp": {"servers": {"boardview": {"type": "local", "command": cmd[cmd.index("--") + 1:]}}}}), encoding="utf-8")
        return 0, "ok"

    monkeypatch.setattr(assistants, "opencode_cli", lambda: "opencode")
    monkeypatch.setattr(assistants, "_run", run)
    assert [(o.assistant, o.state) for o in assistants.connect(command)] == [("OpenCode", "ligado")]
    assert calls == [["opencode", "mcp", "add", "--global", "boardview", "--", command[0]]]
    assert [o.state for o in assistants.connect(command)] == ["ja"] and len(calls) == 1
    assert [o.state for o in assistants.disconnect(command)] == ["desligado"]
    assert json.loads(config.read_text(encoding="utf-8")) == {"provider": {"p": 1}, "mcp": {"servers": {}}}


def test_assistants_chatgpt_codex(fake_machine, monkeypatch):
    from gdboard import assistants
    tomllib = pytest.importorskip("tomllib")
    monkeypatch.delenv("CODEX_HOME", raising=False)
    folder = fake_machine / ".codex"
    folder.mkdir()
    config = folder / "config.toml"
    original = ('model = "gpt"\n\n[mcp_servers.node_repl]\ncommand = "node"\nargs = ["repl.js"]\n\n'
                '[mcp_servers.node_repl.env]\nA = "1"\n\n[projects.\'C:\\x\']\ntrust_level = "trusted"\n')
    config.write_text(original, encoding="utf-8", newline="")
    command = [str(fake_machine / "GDTech BoardView MCP" / "GDTech_BoardView_MCP.exe")]

    assert [(o.assistant, o.state) for o in assistants.connect(command)] == [("ChatGPT / Codex", "ligado")]
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    assert data["mcp_servers"]["boardview"] == {"command": command[0], "args": []}
    assert data["mcp_servers"]["node_repl"] == {"command": "node", "args": ["repl.js"], "env": {"A": "1"}}
    assert data["model"] == "gpt" and data["projects"] == {"C:\\x": {"trust_level": "trusted"}}
    assert (folder / "config.toml.antes-boardview.bak").read_text(encoding="utf-8") == original
    assert [o.state for o in assistants.connect(command)] == ["ja"]
    # outra instalação por cima: troca a entrada, sem a duplicar
    other = ["python", "-u", "x/servidor.py"]
    assert [o.state for o in assistants.connect(other)] == ["ligado"]
    assert tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]["boardview"] == {"command": "python", "args": ["-u", "x/servidor.py"]}
    assert assistants.disconnect(command) == []
    assert [o.state for o in assistants.disconnect(other)] == ["desligado"]
    assert tomllib.loads(config.read_text(encoding="utf-8")) == tomllib.loads(original)
    # ficheiro estragado: não toca
    config.write_text("isto = = não é TOML", encoding="utf-8")
    assert [o.state for o in assistants.connect(command)] == ["falhou"]
    assert config.read_text(encoding="utf-8") == "isto = = não é TOML"
