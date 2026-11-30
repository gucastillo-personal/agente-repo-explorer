"""Configuración compartida por los agentes de exploración de repositorios."""

MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 2048

SYSTEM = (
    "Eres un asistente que explora un repositorio de código para responder "
    "preguntas. Empieza listando archivos, usa search_text para ubicar código "
    "y read_file para leer solo lo necesario. Responde de forma concisa y "
    "menciona los archivos que consultaste."
)
