"""Leitura do esquema elétrico (PDF) para a ponte dos assistentes: texto de cada página, procura e imagem.

Sem Qt. Usa o motor do visualizador (pdfengine, pdfium) com um documento próprio, por isso não mexe no que o
utilizador tem aberto na janela do esquema. O texto de cada página fica em memória depois da primeira leitura."""
from __future__ import annotations

import base64
import os
import re
import struct
import zlib

MAX_IMAGE_BYTES = 700_000          # PNG maior do que isto é refeito mais pequeno (o resultado vai em base64)
MAX_SIDE = 1600                    # lado maior de uma página inteira, em pixels
REGION = (1400, 1000)              # recorte à volta de um termo, em pixels
REGION_SCALE = 3.0                 # pixels por ponto no recorte (≈ 216 dpi)
_WORD = re.compile(r"[A-Za-z0-9_+\-#*/.]+")


class SchematicError(Exception):
    pass


def png(width, height, rows, gray):
    """PNG de 8 bits (cinza ou RGB) a partir das linhas já prontas, sem dependências."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    head = struct.pack(">IIBBBBB", width, height, 8, 0 if gray else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def _encode(width, height, stride, data):
    """BGRx do pdfium -> PNG. Esquemas a preto e branco saem em cinza (um terço do tamanho)."""
    import numpy as np
    pixels = np.frombuffer(data, dtype=np.uint8).reshape(height, stride)[:, :width * 4].reshape(height, width, 4)
    b, g, r = pixels[:, :, 0].astype(np.int16), pixels[:, :, 1].astype(np.int16), pixels[:, :, 2].astype(np.int16)
    gray = bool(max(int(np.abs(r - g).max()), int(np.abs(g - b).max())) < 24)
    body = pixels[:, :, 1] if gray else pixels[:, :, 2::-1]
    rows = np.zeros((height, 1 + width * (1 if gray else 3)), dtype=np.uint8)       # 1.º byte de cada linha: filtro 0
    rows[:, 1:] = body.reshape(height, -1)
    return png(width, height, rows.tobytes(), gray)


def _clean(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufffe", "").replace("\x02", "-")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


class Schematic:
    """Um PDF de esquema aberto para leitura."""

    def __init__(self, path):
        try:
            from .pdfengine import PdfEngine
        except ImportError as exc:
            raise SchematicError("Falta o pacote pypdfium2 para ler o PDF do esquema.") from exc
        try:
            self.engine = PdfEngine(path)
        except Exception as exc:  # noqa — PDF estragado ou com palavra-passe
            raise SchematicError(f"Não consegui abrir o PDF {os.path.basename(path)}: {exc}") from None
        self.path = path
        self.stamp = _stamp(path)
        self._raw = {}             # página -> PageText só com o texto
        self._text = {}            # página -> texto limpo
        self._common = None        # linhas repetidas em muitas páginas

    @property
    def pages(self):
        return self.engine.n

    def close(self):
        self.engine.close()

    def _index(self, i):
        if i not in self._raw:
            self._raw[i] = self.engine.index_page(i, boxes=False)
        return self._raw[i]

    def text(self, i):
        """Texto limpo da página, sem as linhas compridas que se repetem em mais de metade das páginas
        (avisos legais e rodapés, que só gastariam o espaço do assistente)."""
        if i not in self._text:
            lines = _clean(self._index(i).text).split("\n")
            skip = self._repeated()
            self._text[i] = "\n".join(line if len(line) <= 200 else line[:120] + "…" for line in lines if line not in skip)
        return self._text[i]

    def _repeated(self):
        if self._common is None:
            seen = {}
            for i in range(self.pages):
                for line in {x for x in _clean(self._index(i).text).split("\n") if len(x) > 40}:
                    seen[line] = seen.get(line, 0) + 1
            self._common = {line for line, n in seen.items() if self.pages >= 4 and n * 2 > self.pages}
        return self._common

    def page_number(self, value):
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise SchematicError("Indica o número da página (a primeira é a 1).") from None
        if not 1 <= number <= self.pages:
            raise SchematicError(f"O esquema tem {self.pages} páginas; a {number} não existe.")
        return number - 1

    # ------------------------------------------------------------------ procurar
    def search(self, term, whole=True, limit=30, lines=3):
        """Páginas onde o termo aparece, com quantas vezes e as linhas de texto onde está."""
        term = (term or "").strip()
        if not term:
            raise SchematicError("Indica o texto a procurar.")
        hits, total = [], 0
        for i in range(self.pages):
            page = self._index(i)
            found = page.find(term, whole_word=whole)
            if not found:
                continue
            total += len(found)
            context = []
            for a, b in found:
                la, lb = page.line_at(a)
                line = " ".join(page.text_range(la, lb).split())[:160]
                if line and line not in context:
                    context.append(line)
                if len(context) >= lines:
                    break
            hits.append({"pagina": i + 1, "vezes": len(found), "linhas": context})
        shown = hits[:max(1, int(limit))]
        out = {"texto": term, "ocorrencias": total, "paginas_com_ocorrencias": len(hits), "paginas": shown}
        if len(hits) > len(shown):
            out["paginas_por_mostrar"] = len(hits) - len(shown)
        if not hits and whole:
            loose = self.search(term, whole=False, limit=limit, lines=lines)
            if loose["ocorrencias"]:
                loose["nota"] = "Não há a palavra inteira; isto são ocorrências dentro de outras palavras."
                return loose
        return out

    # ------------------------------------------------------------------ ler uma página
    def page(self, i, start=0, limit=6000, names=None, nets=None):
        """Texto de uma página e, se forem dados, os componentes e as redes da placa que lá aparecem."""
        text = self.text(i)
        start = max(0, int(start))
        limit = max(200, int(limit))
        part = text[start:start + limit]
        out = {"pagina": i + 1, "paginas": self.pages, "caracteres": len(text), "texto": part}
        if start + limit < len(text):
            out["continua_em"] = start + limit
        if not text:
            out["nota"] = "Esta página não tem texto (pode ser uma imagem digitalizada). Usa a imagem da página."
        words = {w.upper().strip(".") for w in _WORD.findall(text)}
        for key, table, cap in (("componentes", names, 120), ("redes", nets, 80)):
            if table:
                found = sorted((table[w] for w in words if w in table), key=_natural)
                out[key] = found[:cap]
                if len(found) > cap:
                    out[key + "_total"] = len(found)
        return out

    # ------------------------------------------------------------------ imagem
    def image(self, i, around="", zoom=1.0, occurrence=1):
        """PNG de uma página inteira ou, com «around», de um recorte centrado nesse texto."""
        pw, ph = self.engine.sizes[i]
        zoom = min(max(float(zoom or 1.0), 0.25), 4.0)
        info = {"pagina": i + 1, "paginas": self.pages}
        center = None
        if around:
            page = self.engine.index_page(i, boxes=True)
            found = page.find(around, whole_word=True) or page.find(around, whole_word=False)
            if not found:
                raise SchematicError(f"«{around}» não aparece na página {i + 1}. Usa a procura no esquema para saber em que página está.")
            a, b = found[min(max(int(occurrence or 1), 1), len(found)) - 1]
            rects = page.rects(a, b)
            if rects:
                center = ((rects[0][0] + rects[-1][2]) / 2, (rects[0][1] + rects[-1][3]) / 2)
            info.update(centrado_em=around, ocorrencias_na_pagina=len(found))
        scale = REGION_SCALE * zoom if center else min(MAX_SIDE / max(pw, ph), 3.0) * zoom
        for _ in range(6):
            full_w, full_h = max(int(round(pw * scale)), 1), max(int(round(ph * scale)), 1)
            if center:
                w, h = min(REGION[0], full_w), min(REGION[1], full_h)
                x0 = int(min(max(center[0] * scale - w / 2, 0), full_w - w))
                y0 = int(min(max(center[1] * scale - h / 2, 0), full_h - h))
            else:
                x0, y0, w, h = 0, 0, full_w, full_h
            drawn = self.engine.render(i, scale, x0, y0, w, h, pad=0)
            if drawn is None:
                raise SchematicError("Não consegui desenhar a página.")
            data = _encode(*drawn)
            if len(data) <= MAX_IMAGE_BYTES:
                break
            scale *= 0.75
        info.update(largura=drawn[0], altura=drawn[1], pixels_por_ponto=round(scale, 2), recorte=bool(center),
                    imagem_png=base64.b64encode(data).decode("ascii"))
        return info


def _natural(name):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def _stamp(path):
    try:
        st = os.stat(path)
        return (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)
    except OSError:
        return (os.path.normcase(os.path.abspath(path)), 0, 0)


_OPEN = {}


def get(path):
    """O esquema aberto para este ficheiro (reaberto se o ficheiro mudou). Fica um de cada vez em memória."""
    if not path or not os.path.isfile(path):
        raise SchematicError(f"Não encontro o PDF {path}.")
    stamp = _stamp(path)
    doc = _OPEN.get("doc")
    if doc is not None and doc.stamp == stamp:
        return doc
    if doc is not None:
        doc.close()
        _OPEN.clear()
    _OPEN["doc"] = Schematic(path)
    return _OPEN["doc"]
