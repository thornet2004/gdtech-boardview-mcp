"""Ponte: deixa outro programa do mesmo utilizador (um assistente de IA, por um servidor MCP) acompanhar a
reparação na janela que está aberta — saber que placa e que componente estão à vista, consultar redes e
componentes, usar as ferramentas de conserto e apontar coisas na placa.

Canal local (QLocalServer: named pipe no Windows, socket de domínio no Linux), só para o utilizador atual.
Uma linha JSON por pedido e uma por resposta:

    {"id": 1, "cmd": "componente", "args": {"nome": "U12"}}
    {"id": 1, "ok": true, "result": {...}}

As consultas (funções soltas abaixo) não dependem da interface e são testadas sem janela. Desligar a ponte:
variável de ambiente GDBOARD_PONTE=0.
"""
from __future__ import annotations

import json
import math
import os
import sys

from .info import package_of, size_text, value_of
from .parsers import BOTH, BOTTOM, TOP
from .theme import component_type
from . import tools as T

SERVER_NAME = "GDTechBoardView-ponte"
PROTOCOL = 1
MAX_LINE = 1 << 20
SIDES = {TOP: "cima", BOTTOM: "baixo", BOTH: "ambos"}
KINDS = {"CapacitorColor": "condensador", "ResistorColor": "resistência", "InductorColor": "bobina",
         "FuseColor": "fusível", "JumperColor": "jumper", "ICColor": "integrado"}
MARK_COLORS = {"vermelho": (255, 80, 80, 255), "amarelo": (255, 190, 40, 255), "verde": (60, 200, 110, 255),
               "azul": (90, 160, 255, 255), "roxo": (190, 120, 255, 255)}


class BridgeError(Exception):
    """Pedido que não se pode cumprir; a mensagem vai tal e qual para quem pediu."""


# ---------------------------------------------------------------------------------------- consultas
def ptypes_of(board):
    return [component_type(p.name) for p in board.parts]


def _limit(value, default, top):
    try:
        return max(1, min(top, int(value)))
    except (TypeError, ValueError):
        return default


def find_part(board, name):
    pi = board.part_index.get(str(name or "").strip().upper())
    if pi is None:
        raise BridgeError(f"Não há nenhum componente chamado «{name}» nesta placa.")
    return pi


def find_net(board, name):
    key = str(name or "").strip()
    ni = board.net_index.get(key)
    if ni is None:
        low = key.lower()
        ni = next((i for i, n in enumerate(board.nets) if n.lower() == low), None)
    if ni is None:
        raise BridgeError(f"Não há nenhuma rede chamada «{name}» nesta placa.")
    return int(ni)


def find_pin(board, label):
    """«U12.3» (componente.pino, pelo número ou pelo nome do pino)."""
    name, _, pin = str(label or "").strip().rpartition(".")
    if not name or not pin:
        raise BridgeError("Um pino indica-se como componente.pino, por exemplo «U12.3».")
    pi = find_part(board, name)
    for i in board.parts[pi].pins:
        if board.num[i] == pin or board.pname[i].upper() == pin.upper():
            return int(i)
    raise BridgeError(f"O componente {board.parts[pi].name} não tem o pino «{pin}».")


def zone(board, x, y):
    """Onde fica um ponto na placa, em palavras (para quem está a olhar para ela)."""
    x0, y0, x1, y1 = board.bounds
    fx = (x - x0) / ((x1 - x0) or 1.0)
    fy = (y - y0) / ((y1 - y0) or 1.0)
    horizontal = "esquerda" if fx < 1 / 3 else "direita" if fx > 2 / 3 else "centro"
    vertical = "baixo" if fy < 1 / 3 else "cima" if fy > 2 / 3 else "meio"
    return f"{horizontal}/{vertical} ({round(fx * 100)}%, {round(fy * 100)}%)"


def part_brief(board, ptypes, pi, notes=None):
    p = board.parts[pi]
    row = {"nome": p.name, "tipo": KINDS.get(ptypes[pi], "outro"), "lado": SIDES.get(p.side, "?"), "pinos": len(p.pins)}
    value = value_of(p, ptypes[pi])
    if value:
        row["valor"] = value
    package = package_of(p)
    if package:
        row["encapsulamento"] = package
    if notes is not None:
        note = notes.get(p.name)
        if note:
            row["nota"] = {"etiqueta": note.get("tag", ""), "texto": note.get("text", "")}
        if notes.is_checked(p.name):
            row["verificado"] = True
    return row


def part_info(board, ptypes, pi, notes=None, max_pins=64):
    p = board.parts[pi]
    row = part_brief(board, ptypes, pi, notes)
    row.update(descricao=p.mfg or "", footprint=p.footprint or "", smd=bool(p.smd), mecanico=bool(p.is_mech),
               tamanho=size_text(board, p) or "", centro=[round(p.center[0], 1), round(p.center[1], 1)],
               zona=zone(board, *p.center))
    pins = [{"pino": board.num[i], "nome": board.pname[i] if board.pname[i] != board.num[i] else "",
             "rede": board.nets[board.net[i]]} for i in p.pins[:max_pins]]
    row["lista_pinos"] = pins
    if len(p.pins) > max_pins:
        row["pinos_omitidos"] = len(p.pins) - max_pins
    nets = {}
    for i in p.pins:
        nets[board.nets[board.net[i]]] = nets.get(board.nets[board.net[i]], 0) + 1
    row["redes"] = [{"rede": name, "pinos": count} for name, count in sorted(nets.items(), key=lambda kv: -kv[1])][:40]
    row["redes_total"] = len(nets)
    return row


def net_info(board, ptypes, ni, notes=None, max_parts=40):
    pins = board.net_pins[ni]
    by_part = {}
    loose = 0
    for i in pins:
        pi = int(board.part[i])
        if pi < 0:
            loose += 1
            continue
        by_part.setdefault(pi, []).append(board.num[i])
    rows = []
    for pi, numbers in by_part.items():
        row = part_brief(board, ptypes, pi, notes)
        row["pinos_na_rede"] = numbers[:6]
        rows.append(row)
    rows.sort(key=lambda r: (-r["pinos"], r["nome"]))
    counts = {}
    for row in rows:
        counts[row["tipo"]] = counts.get(row["tipo"], 0) + 1
    return {"rede": board.nets[ni], "massa": bool(board.net_is_gnd[ni]), "sem_ligacao": bool(board.net_is_nc[ni]),
            "pinos": len(pins), "pontos_de_teste": loose, "componentes_total": len(rows), "por_tipo": counts,
            "componentes": rows[:max_parts], "componentes_omitidos": max(0, len(rows) - max_parts)}


def search(board, ptypes, query, limit=40):
    description, parts, nets = T.search(board, ptypes, str(query or ""))
    return {"interpretacao": description, "componentes_total": len(parts), "redes_total": len(nets),
            "componentes": [part_brief(board, ptypes, pi) for pi in parts[:limit]],
            "redes": [board.nets[ni] for ni in nets[:limit]]}


def follow(board, ptypes, ni, limit=60):
    """As redes a que se chega a partir desta passando por bobinas, fusíveis, jumpers e resistências de 0 Ω."""
    rows = []
    for net, depth, via, previous in T.follow_net(board, ptypes, ni)[:limit]:
        rows.append({"rede": board.nets[net], "saltos": depth, "por": board.parts[via].name if via is not None else "",
                     "vinda_de": board.nets[previous] if previous is not None else "", "pinos": len(board.net_pins[net])})
    return rows


def short_candidates(board, ptypes, ni, notes=None, through=True, limit=30, start=0, pending=False):
    """Condensadores da rede (e das redes ligadas por componentes de passagem), pela ordem em que convém
    percorrê-los na placa. É a lista do «caçar curto»."""
    nets = [row[0] for row in T.follow_net(board, ptypes, ni)] if through else [ni]
    rows = []
    for item in T.caps_on_nets(board, ptypes, nets):
        row = {"nome": item["name"], "lado": SIDES.get(item["side"], "?"), "valor": item["value"], "rede": item["net"],
               "outro_pino": item["other"], "para_massa": bool(item["to_gnd"]),
               "zona": zone(board, *board.parts[item["pi"]].center)}
        if notes is not None and notes.is_checked(item["name"]):
            row["verificado"] = True
        rows.append(row)
    total, todo = len(rows), sum(1 for row in rows if not row.get("verificado"))
    for order, row in enumerate(rows, 1):
        row["ordem"] = order
    if pending:
        rows = [row for row in rows if not row.get("verificado")]
    page = rows[start:start + limit]
    return {"rede": board.nets[ni], "redes_incluidas": [board.nets[n] for n in nets][:40], "total": total,
            "por_verificar": todo, "condensadores": page, "restam_depois_destes": max(0, len(rows) - start - len(page))}


def neighbours(board, ptypes, pi, count=12):
    """Os componentes mais próximos, no mesmo lado — para dizer «está junto ao U7»."""
    here = board.parts[pi]
    rows = []
    for other in board.parts:
        if other.index == pi or not other.pins or other.is_mech or (other.side != here.side and BOTH not in (other.side, here.side)):
            continue
        distance = math.hypot(other.center[0] - here.center[0], other.center[1] - here.center[1])
        rows.append((distance, other.index))
    rows.sort()
    out = []
    for distance, index in rows[:count]:
        other = board.parts[index]
        dx, dy = other.center[0] - here.center[0], other.center[1] - here.center[1]
        direction = ("direita" if dx > 0 else "esquerda") if abs(dx) >= abs(dy) else ("cima" if dy > 0 else "baixo")
        out.append(dict(part_brief(board, ptypes, index), distancia=round(distance, 1), direcao=direction))
    return out


def overview(board, ptypes, top=25):
    """Retrato da placa para quem chega: o que é grande, o que é ligador, que redes alimentam mais coisas."""
    counts = {}
    for kind in ptypes:
        counts[KINDS.get(kind, "outro")] = counts.get(KINDS.get(kind, "outro"), 0) + 1
    big = sorted((p for p in board.parts if not p.is_mech), key=lambda p: -len(p.pins))[:top]
    nets = sorted((i for i in range(len(board.nets)) if not board.net_is_gnd[i] and not board.net_is_nc[i]),
                  key=lambda i: -len(board.net_pins[i]))[:top]
    return {"ficheiro": os.path.basename(board.path or ""), "formato": board.format_name, "componentes": len(board.parts),
            "pinos": len(board.x), "redes": len(board.nets), "por_tipo": counts,
            "maiores_componentes": [dict(part_brief(board, ptypes, p.index), descricao=(p.mfg or "")[:80]) for p in big],
            "redes_com_mais_pinos": [{"rede": board.nets[i], "pinos": len(board.net_pins[i])} for i in nets]}


# ---------------------------------------------------------------------------------------- a ponte
class Bridge:
    """Atende os pedidos sobre a janela principal. ``handle`` serve um pedido já descodificado e é o que os
    testes chamam; ``listen`` abre o canal local."""

    def __init__(self, window):
        self.w = window
        self.server = None
        self._ptypes = {}        # id(placa) -> tipos dos componentes

    # ---------------------------------------------------------------- canal
    def listen(self, name=SERVER_NAME):
        from PySide6.QtNetwork import QLocalServer
        self.server = QLocalServer(self.w)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)     # só o utilizador atual
        QLocalServer.removeServer(name)                                  # sobra de um programa que fechou mal
        if not self.server.listen(name):
            self.server = None
            return False
        self.server.newConnection.connect(self._connection)
        return True

    def _connection(self):
        sock = self.server.nextPendingConnection()
        if sock is None:
            return
        buf = bytearray()

        def read():
            buf.extend(bytes(sock.readAll()))
            if len(buf) > MAX_LINE:
                sock.abort()
                return
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                if line.strip():
                    sock.write(self.handle_line(line) + b"\n")
                    sock.flush()
        sock.readyRead.connect(read)
        sock.disconnected.connect(sock.deleteLater)

    def handle_line(self, line: bytes) -> bytes:
        ident = None
        try:
            request = json.loads(line.decode("utf-8"))
            if not isinstance(request, dict):
                raise BridgeError("O pedido tem de ser um objeto JSON.")
            ident = request.get("id")
            reply = {"id": ident, "ok": True, "result": self.handle(request.get("cmd"), request.get("args") or {})}
        except BridgeError as exc:
            reply = {"id": ident, "ok": False, "error": str(exc)}
        except ValueError:
            reply = {"id": ident, "ok": False, "error": "O pedido não é JSON válido."}
        except Exception as exc:  # noqa — uma falha num pedido não derruba o programa
            reply = {"id": ident, "ok": False, "error": f"Erro interno: {type(exc).__name__}: {exc}"}
        return json.dumps(reply, ensure_ascii=False).encode("utf-8")

    def handle(self, cmd, args):
        method = getattr(self, "cmd_" + str(cmd or ""), None)
        if method is None or not isinstance(args, dict):
            raise BridgeError(f"Comando desconhecido: {cmd}. Comandos: {', '.join(self.commands())}.")
        return method(args)

    def commands(self):
        return sorted(name[4:] for name in dir(self) if name.startswith("cmd_"))

    # ---------------------------------------------------------------- contexto
    def _doc(self):
        d = self.w.current_doc()
        if d is None or d.board is None:
            others = [os.path.basename(x.path) for x in self.w.docs if x.board is not None]
            raise BridgeError("Não há nenhuma placa na aba à vista." + (f" Abas com placa: {', '.join(others)}." if others else
                              " Abre um boardview primeiro (Ficheiro → Abrir, ou o comando «abrir»)."))
        return d

    def _types(self, d):
        types = getattr(d.canvas, "ptype", None)
        if types is not None and len(types) == len(d.board.parts):
            return types
        key = id(d.board)
        if key not in self._ptypes:
            self._ptypes = {key: ptypes_of(d.board)}
        return self._ptypes[key]

    def _selection(self, d):
        b, c = d.board, d.canvas
        out = {"componente": "", "pino": "", "rede": ""}
        if c.sel_pin is not None:
            i = int(c.sel_pin)
            out.update(pino=b.pin_label(i), rede=b.nets[b.net[i]])
            if int(b.part[i]) >= 0:
                out["componente"] = b.parts[int(b.part[i])].name
        elif c.sel_part is not None:
            out["componente"] = b.parts[c.sel_part].name
        if c.sel_net is not None:
            out["rede"] = b.nets[c.sel_net]
        return out

    # ---------------------------------------------------------------- ver
    def cmd_estado(self, args):
        """O que está aberto e o que está selecionado."""
        version = getattr(sys.modules.get(__package__ + ".main"), "APP_VERSION", "")
        tabs = []
        current = self.w.current_doc()
        for index, d in enumerate(self.w.docs):
            if d.is_home:
                continue
            tabs.append({"aba": index, "ficheiro": d.path, "carregada": d.board is not None, "ativa": d is current,
                         "esquema_pdf": d.pdf_path or ""})
        out = {"programa": "GDTech BoardView", "versao": version, "protocolo": PROTOCOL, "abas": tabs, "placa": None,
               "a_carregar": self.w._thread is not None}
        if current is not None and current.board is not None:
            b = current.board
            out["placa"] = {"ficheiro": current.path, "formato": b.format_name, "componentes": len(b.parts), "pinos": len(b.x),
                            "redes": len(b.nets), "lado_a_vista": SIDES.get(current.canvas.side, "?"),
                            "vista_dupla": bool(current.canvas.dual_view), "esquema_pdf": current.pdf_path or ""}
            out["selecao"] = self._selection(current)
        return out

    def cmd_selecao(self, args):
        """O que o utilizador tem selecionado, com o detalhe do componente, do pino e da rede."""
        d = self._doc()
        b, c, types = d.board, d.canvas, self._types(d)
        out = self._selection(d)
        if out["componente"]:
            out["detalhe_componente"] = part_info(b, types, find_part(b, out["componente"]), d.notes)
        if c.sel_pin is not None:
            i = int(c.sel_pin)
            out["detalhe_pino"] = {"pino": b.num[i], "nome": b.pname[i] if b.pname[i] != b.num[i] else "",
                                   "lado": SIDES.get(int(b.side[i]), "?"), "zona": zone(b, float(b.x[i]), float(b.y[i]))}
        if out["rede"]:
            out["detalhe_rede"] = net_info(b, types, find_net(b, out["rede"]), d.notes, max_parts=25)
        if not (out["componente"] or out["rede"]):
            out["aviso"] = "Nada selecionado na placa."
        return out

    def cmd_resumo(self, args):
        d = self._doc()
        return overview(d.board, self._types(d), _limit(args.get("quantos"), 25, 60))

    def cmd_componente(self, args):
        d = self._doc()
        return part_info(d.board, self._types(d), find_part(d.board, args.get("nome")), d.notes)

    def cmd_rede(self, args):
        d = self._doc()
        return net_info(d.board, self._types(d), find_net(d.board, args.get("nome")), d.notes, _limit(args.get("max"), 40, 300))

    def cmd_procurar(self, args):
        d = self._doc()
        return search(d.board, self._types(d), args.get("texto"), _limit(args.get("max"), 40, 200))

    def cmd_vizinhos(self, args):
        d = self._doc()
        return neighbours(d.board, self._types(d), find_part(d.board, args.get("nome")), _limit(args.get("quantos"), 12, 40))

    def cmd_seguir_rede(self, args):
        d = self._doc()
        ni = find_net(d.board, args.get("nome"))
        rows = follow(d.board, self._types(d), ni)
        if args.get("mostrar", True):
            d.canvas.set_group_nets({find_net(d.board, row["rede"]) for row in rows})
            d.canvas.select_net(ni, zoom=False)
        return {"rede": d.board.nets[ni], "redes": rows}

    def cmd_curto(self, args):
        """A lista do «caçar curto»: condensadores da rede, por ordem de percurso."""
        d = self._doc()
        ni = find_net(d.board, args.get("nome"))
        try:
            start = max(0, int(args.get("a_partir_de") or 0))
        except (TypeError, ValueError):
            start = 0
        out = short_candidates(d.board, self._types(d), ni, d.notes, bool(args.get("seguir", True)),
                               _limit(args.get("max"), 30, 200), start, bool(args.get("so_por_verificar")))
        if args.get("mostrar", True):
            marks = {find_part(d.board, row["nome"]): MARK_COLORS["verde" if row.get("verificado") else "amarelo"]
                     for row in out["condensadores"]}
            d.canvas.set_part_marks(marks)
            d.canvas.select_net(ni, zoom=False)
        return out

    def cmd_comparar(self, args):
        """Diferenças entre a placa à vista e outro ficheiro (outra revisão)."""
        from . import parsers
        from .board import Board
        d = self._doc()
        path = str(args.get("ficheiro") or "")
        if not os.path.isfile(path):
            raise BridgeError(f"Não encontro o ficheiro {path}.")
        try:
            other = Board(parsers.load_file(path), path)
        except Exception as exc:  # noqa
            raise BridgeError(f"Não consegui abrir {os.path.basename(path)}: {exc}") from None
        rows = T.compare_boards(d.board, other, self._types(d))
        limit = _limit(args.get("max"), 150, 600)
        counts = {}
        for category, _name, _detail, _pi in rows:
            counts[category] = counts.get(category, 0) + 1
        return {"com": os.path.basename(path), "total": len(rows), "por_categoria": counts,
                "diferencas": [{"categoria": c, "nome": n, "detalhe": t} for c, n, t, _pi in rows[:limit]]}

    # ---------------------------------------------------------------- apontar
    def cmd_mostrar(self, args):
        """Seleciona e centra um componente, um pino («U12.3») ou uma rede na janela do utilizador."""
        d = self._doc()
        b, c = d.board, d.canvas
        zoom = bool(args.get("zoom", True))
        if args.get("pino"):
            i = find_pin(b, args["pino"])
            c.select_pin(i, zoom=zoom)
            return {"mostrado": b.pin_label(i), "rede": b.nets[b.net[i]], "lado_a_vista": SIDES.get(c.side, "?")}
        if args.get("componente"):
            pi = find_part(b, args["componente"])
            c.select_part(pi, zoom=zoom)
            return {"mostrado": b.parts[pi].name, "lado_a_vista": SIDES.get(c.side, "?")}
        if args.get("rede"):
            ni = find_net(b, args["rede"])
            c.select_net(ni, zoom=zoom)
            return {"mostrado": b.nets[ni], "pinos": len(b.net_pins[ni]), "lado_a_vista": SIDES.get(c.side, "?")}
        raise BridgeError("Indica «componente», «pino» ou «rede».")

    def cmd_marcar(self, args):
        """Pinta um grupo de componentes na placa (lista vazia limpa as marcas)."""
        d = self._doc()
        names = args.get("componentes") or []
        if not isinstance(names, list):
            raise BridgeError("«componentes» é uma lista de nomes.")
        color = MARK_COLORS.get(str(args.get("cor") or "amarelo").lower())
        if color is None:
            raise BridgeError("Cores: " + ", ".join(MARK_COLORS) + ".")
        marks, missing = {}, []
        for name in names[:500]:
            pi = d.board.part_index.get(str(name).strip().upper())
            if pi is None:
                missing.append(str(name))
            else:
                marks[pi] = color
        d.canvas.set_part_marks(marks)
        if marks and args.get("enquadrar", True):
            d.canvas.fit_parts(list(marks))
        return {"marcados": len(marks), "nao_encontrados": missing[:50]}

    def cmd_limpar(self, args):
        d = self._doc()
        d.canvas.set_part_marks({})
        d.canvas.set_group_nets(set())
        d.canvas.clear_selection()
        return {"limpo": True}

    def cmd_lado(self, args):
        d = self._doc()
        want = str(args.get("lado") or "virar").lower()
        if want in ("cima", "top", "superior"):
            d.canvas.set_side(TOP)
        elif want in ("baixo", "bottom", "inferior"):
            d.canvas.set_side(BOTTOM)
        elif want == "virar":
            d.canvas.flip_side()
        else:
            raise BridgeError("Lado: «cima», «baixo» ou «virar».")
        return {"lado_a_vista": SIDES.get(d.canvas.side, "?")}

    # ---------------------------------------------------------------- notas da reparação
    def cmd_notas(self, args):
        d = self._doc()
        rows = [{"componente": name, "etiqueta": note.get("tag", ""), "texto": note.get("text", ""), "quando": note.get("time", "")}
                for name, note in sorted(d.notes.notes.items())] if d.notes else []
        return {"notas": rows, "verificados": sorted(d.notes.checked) if d.notes else []}

    def cmd_nota(self, args):
        """Escreve (ou apaga, com «apagar») a nota de um componente. Etiquetas: as do programa."""
        from .notes import TAGS
        d = self._doc()
        name = d.board.parts[find_part(d.board, args.get("componente"))].name
        if args.get("apagar"):
            self.w.remove_note(name)
            return {"componente": name, "apagada": True}
        tags = [tag for tag, _ in TAGS]
        tag = next((t for t in tags if t.lower() == str(args.get("etiqueta") or "Nota").lower()), None)
        if tag is None:
            raise BridgeError("Etiquetas: " + ", ".join(tags) + ".")
        self.w.set_note(name, tag, str(args.get("texto") or "")[:500])
        return {"componente": name, "etiqueta": tag}

    def cmd_verificado(self, args):
        """Marca (ou desmarca) um componente como já medido no caçar curto."""
        d = self._doc()
        name = d.board.parts[find_part(d.board, args.get("componente"))].name
        on = bool(args.get("sim", True))
        d.notes.set_checked(name, on)
        self.w._notes_changed(d)
        return {"componente": name, "verificado": on}

    # ---------------------------------------------------------------- esquema (PDF)
    def _pdf_tab(self):
        d = self.w.current_doc()
        if d is None or getattr(d, "is_home", False):
            raise BridgeError("Abre primeiro o boardview da placa; o esquema fica ligado à aba dela.")
        return d

    def _schematic(self):
        from . import schematic
        d = self._pdf_tab()
        if not d.pdf_path or not os.path.isfile(d.pdf_path):
            raise BridgeError("Esta placa ainda não tem esquema. Pede o PDF ao utilizador (F4 na janela) ou indica-o no comando «esquema» com «ficheiro».")
        try:
            return d, schematic, schematic.get(d.pdf_path)
        except schematic.SchematicError as exc:
            raise BridgeError(str(exc)) from None

    def _schematic_window(self, d, show=True):
        """A janela do esquema com o PDF da aba (aberta se «show»). None se o programa não a conseguir abrir."""
        w = self.w.pdf_win
        if w is None or not w.isVisible():
            if not show:
                return None
            w = self.w._schematic_window()
            if w is None:
                return None
        w.show_doc_pdf(d.pdf_path)
        if show:
            w.show()
            w.raise_()
        return w

    def cmd_esquema(self, args):
        """O esquema (PDF) da placa à vista: ficheiro e páginas. «ficheiro» liga um PDF à placa; «mostrar» abre a
        janela do esquema; «pagina» salta para essa página."""
        from . import schematic
        d = self._pdf_tab()
        path = str(args.get("ficheiro") or "").strip()
        if path:
            if not os.path.isfile(path) or not path.lower().endswith(".pdf"):
                raise BridgeError(f"Não encontro o PDF {path}.")
            self.w._pdf_chosen(os.path.abspath(path))
        if not d.pdf_path or not os.path.isfile(d.pdf_path):
            return {"ficheiro": "", "a_seguir": "Esta placa não tem esquema ligado. Pede o PDF ao utilizador (F4 na janela do BoardView) ou passa «ficheiro»."}
        try:
            doc = schematic.get(d.pdf_path)
            page = doc.page_number(args["pagina"]) if args.get("pagina") is not None else None
        except schematic.SchematicError as exc:
            raise BridgeError(str(exc)) from None
        show = bool(args.get("mostrar")) or page is not None or bool(path)
        w = self._schematic_window(d, show)
        if w is not None and page is not None:
            w.view.go_page(page)
        out = {"ficheiro": d.pdf_path, "paginas": doc.pages, "janela_aberta": bool(w is not None and w.isVisible())}
        if page is not None:
            out["pagina_a_vista"] = page + 1
        return out

    def cmd_esquema_procurar(self, args):
        """Procura um componente, uma rede ou um texto no esquema: páginas, quantas vezes e as linhas onde está.
        Com «mostrar» (por omissão) salta para a primeira ocorrência na janela do esquema."""
        d, schematic, doc = self._schematic()
        try:
            out = doc.search(str(args.get("texto") or ""), limit=int(args.get("max") or 30))
        except schematic.SchematicError as exc:
            raise BridgeError(str(exc)) from None
        if out["ocorrencias"] and args.get("mostrar", True):
            w = self._schematic_window(d, True)
            if w is not None:
                w.find(out["texto"], "text")
                out["mostrado_na_janela"] = True
        return out

    def cmd_esquema_pagina(self, args):
        """O texto de uma página do esquema e os componentes e redes da placa que lá aparecem."""
        d, schematic, doc = self._schematic()
        names = nets = None
        if d.board is not None:
            names = {p.name.upper(): p.name for p in d.board.parts}
            nets = {n.upper(): n for i, n in enumerate(d.board.nets) if n and len(n) > 2 and not d.board.net_is_gnd[i]}
        try:
            return doc.page(doc.page_number(args.get("pagina")), int(args.get("a_partir_de") or 0), int(args.get("max") or 6000), names, nets)
        except schematic.SchematicError as exc:
            raise BridgeError(str(exc)) from None

    def cmd_esquema_imagem(self, args):
        """Imagem (PNG) de uma página do esquema, inteira ou recortada à volta de um texto («em_torno_de»)."""
        d, schematic, doc = self._schematic()
        try:
            return doc.image(doc.page_number(args.get("pagina")), str(args.get("em_torno_de") or "").strip(),
                             args.get("zoom") or 1.0, args.get("ocorrencia") or 1)
        except (TypeError, ValueError):
            raise BridgeError("O zoom tem de ser um número (1 é o normal).") from None
        except schematic.SchematicError as exc:
            raise BridgeError(str(exc)) from None

    # ---------------------------------------------------------------- abrir / abas
    def cmd_abrir(self, args):
        """Abre um boardview (ou um PDF de esquema) na janela. O carregamento é em segundo plano: confirmar com «estado»."""
        path = str(args.get("ficheiro") or "")
        if not os.path.isfile(path):
            raise BridgeError(f"Não encontro o ficheiro {path}.")
        self.w.open_paths([path])
        return {"a_abrir": os.path.abspath(path)}

    def cmd_aba(self, args):
        try:
            index = int(args.get("aba"))
        except (TypeError, ValueError):
            raise BridgeError("Indica o número da aba (ver «estado»).") from None
        if not 0 <= index < len(self.w.docs) or self.w.docs[index].is_home:
            raise BridgeError("Essa aba não existe.")
        self.w.tabbar.setCurrentIndex(index)
        return {"aba": index, "ficheiro": self.w.docs[index].path}

    def cmd_janela(self, args):
        """Traz a janela do programa para a frente."""
        if self.w.isMinimized():
            self.w.showNormal()
        self.w.raise_()
        self.w.activateWindow()
        return {"a_frente": True}


def start(window):
    """Liga a ponte à janela principal. Devolve a ponte, ou None se estiver desligada ou o canal não abrir."""
    if os.environ.get("GDBOARD_PONTE", "1").strip().lower() in ("0", "nao", "não", "off", "false"):
        return None
    bridge = Bridge(window)
    return bridge if bridge.listen() else None
