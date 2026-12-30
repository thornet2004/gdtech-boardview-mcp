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
