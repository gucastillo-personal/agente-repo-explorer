import os
import sys
import anthropic

from fnmatch import fnmatch
from agent_system import MAX_TOKENS, MODEL, SYSTEM



client = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno
MAX_ITERATIONS = 10
MAX_FILE_CHARS = 20_000
MAX_SEARCH_RESULTS = 50
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__"}
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")

PATH_SCHEMA = {"type": "object",
               "properties": {"path": {"type": "string"}},
               "required": ["path"]}
DENY_PATTERNS = [".env", ".env.*", ".git", ".claude", "*.pem", "*.key",
                 "credenciales*", "credentials*", "secrets*", ".vscode"]
ALLOWED_NAMES = {".env.example"}

tools = [
    {"name": "list_files",
     "description": "Lista archivos de un directorio (ruta relativa al repo)",
     "input_schema": PATH_SCHEMA},
    {"name": "read_file",
     "description": "Lee el contenido de un archivo (ruta relativa al repo)",
     "input_schema": PATH_SCHEMA},
    {"name": "search_text",
     "description": "Busca un texto en todos los archivos del repo",
     "input_schema": {"type": "object",
                      "properties": {"query": {"type": "string"}},
                      "required": ["query"]}},
]

def is_denied(relative_path):
    for part in relative_path.split(os.sep):
        name = part.lower()  # en macOS, .ENV abre el mismo archivo que .env
        if name in ALLOWED_NAMES:
            continue
        if any(fnmatch(name, pattern) for pattern in DENY_PATTERNS):
            return True
    return False


def safe_path(path):
    root = os.path.realpath(ROOT)
    full = os.path.realpath(os.path.join(root, path))  # resuelve symlinks
    if os.path.commonpath([root, full]) != root:
        raise ValueError("Ruta fuera del repositorio")
    if is_denied(os.path.relpath(full, root)):
        raise PermissionError("Archivo bloqueado")
    return full


def list_files(path):
    folder = safe_path(path)
    visible = []
    for name in os.listdir(folder):
        try:
            safe_path(os.path.join(folder, name))
        except (ValueError, PermissionError):
            continue
        visible.append(name)
    return "\n".join(sorted(visible))


def read_file(path):
    with open(safe_path(path), "r", encoding="utf-8", errors="replace") as f:
        content = f.read(MAX_FILE_CHARS + 1)
    if len(content) > MAX_FILE_CHARS:
        content = content[:MAX_FILE_CHARS] + "\n...[archivo truncado]"
    return content


def search_text(query):
    results = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            file_path = os.path.join(dirpath, name)
            try:
                safe_path(file_path)  # nueva
                with open(file_path, "r", encoding="utf-8") as f:
                    for n, line in enumerate(f, 1):
                        if query in line:
                            rel = os.path.relpath(file_path, ROOT)
                            results.append(f"{rel}:{n}: {line.strip()}")
                            if len(results) >= MAX_SEARCH_RESULTS:
                                return "\n".join(results)
            except (ValueError, OSError):  # PermissionError es un OSError
                continue
    return "\n".join(results) or "Sin resultados"


def run_tool(name, args):
    """Devuelve (contenido, es_error)."""
    try:
        if name == "list_files":
            return list_files(args["path"]), False
        if name == "read_file":
            return read_file(args["path"]), False
        if name == "search_text":
            return search_text(args["query"]), False
        return f"Herramienta desconocida: {name}", True
    except Exception as e:
        return f"Error: {e}", True


def run_agent(question):
    messages = [{"role": "user", "content": question}]
    for _ in range(MAX_ITERATIONS):
        resp = client.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM,
            tools=tools, messages=messages)
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                print(f"-> {b.name}({b.input})")
                content, is_error = run_tool(b.name, b.input)
                results.append({"type": "tool_result", "tool_use_id": b.id,
                                "content": content, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    return "Se alcanzó el límite de iteraciones sin una respuesta final."


if __name__ == "__main__":
    print(f"Explorando: {ROOT}")
    while True:
        q = input("\nPregunta (enter para salir): ").strip()
        if not q:
            break
        print(run_agent(q))