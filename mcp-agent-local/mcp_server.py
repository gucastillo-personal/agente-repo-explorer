import os
import sys
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from contextlib import contextmanager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import agent_manual

# Carpeta que el servidor tiene permitido explorar
root = (os.environ.get("REPO_ROOT")
        or os.environ.get("CLAUDE_PROJECT_DIR")
        or PROJECT_ROOT)
agent_manual.ROOT = os.path.abspath(root)

mcp = MCPServer("repo-explorer")


@contextmanager
def errores_para_el_modelo():
    """Traduce errores esperados a mensajes que el modelo puede usar."""
    try:
        yield
    except ValueError as exc:
        raise ToolError("Ruta fuera del repositorio. Usá una ruta relativa a la raíz.") from exc
    except PermissionError as exc:
        raise ToolError("Ese archivo está bloqueado por seguridad.") from exc
    except FileNotFoundError as exc:
        raise ToolError("La ruta no existe. Usá list_files para ver las opciones.") from exc
    except NotADirectoryError as exc:
        raise ToolError("Es un archivo, no un directorio. Usá read_file.") from exc
    except IsADirectoryError as exc:
        raise ToolError("Es un directorio, no un archivo. Usá list_files.") from exc


@mcp.tool()
def list_files(path: str = ".") -> str:
    """Lista archivos y carpetas de un directorio. La ruta es relativa a la raíz del repo."""
    with errores_para_el_modelo():
        return agent_manual.list_files(path)


@mcp.tool()
def read_file(path: str) -> str:
    """Lee un archivo de texto del repo (hasta 20.000 caracteres). La ruta es relativa a la raíz."""
    with errores_para_el_modelo():
        return agent_manual.read_file(path)


@mcp.tool()
def search_text(query: str) -> str:
    """Busca un texto literal (distingue mayúsculas) en el repo. Devuelve hasta 50 líneas como archivo:línea."""
    if not query.strip():
        raise ToolError("La búsqueda está vacía. Indicá un texto a buscar.")
    with errores_para_el_modelo():
        return agent_manual.search_text(query)


if __name__ == "__main__":
    mcp.run()