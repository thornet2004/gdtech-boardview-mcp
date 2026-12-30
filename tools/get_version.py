"""Imprime a versão desta edição (lida do código, sem abrir a interface): a do programa e a do servidor MCP,
por exemplo 3.3.2-mcp1.1."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")


def version():
    app = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', open(os.path.join(ROOT, "gdboard", "main.py"), encoding="utf-8").read()).group(1)
    mcp = re.search(r'^VERSION\s*=\s*"([^"]+)"', open(os.path.join(ROOT, "mcp", "servidor.py"), encoding="utf-8").read(), re.M).group(1)
    return f"{app}-mcp{mcp}"


if __name__ == "__main__":
    print(version())
