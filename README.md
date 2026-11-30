# Agente Repo Explorer

Agente de línea de comandos que explora un repositorio local y responde preguntas sobre su código. El modelo decide qué herramienta usar (`list_files`, `read_file`, `search_text`), el código la ejecuta y el resultado vuelve al modelo hasta que responde.

El proyecto tiene **dos implementaciones del mismo agente**, con el mismo prompt, el mismo modelo y las mismas herramientas:

| Archivo | Implementación |
|---|---|
| [agent_manual.py](agent_manual.py) | Hecha a mano con el SDK `anthropic`: el loop, la ejecución de herramientas y el historial los escribe el código. |
| [agent_langgraph.py](agent_langgraph.py) | La misma lógica modelada como grafo de estado con LangGraph. |

## Requisitos

- Python 3.10+ (probado con 3.13)
- Una API key de Anthropic

## Instalación

```bash
git clone https://github.com/gucastillo-personal/agente-repo-explorer.git
cd agente-repo-explorer
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY="tu_key"
```

La variable de entorno hay que **exportarla**: el código no carga archivos `.env` (`.env.example` solo documenta el nombre de la variable).

## Uso

```bash
python agent_manual.py /ruta/al/repo
python agent_langgraph.py /ruta/al/repo
```

Si no se indica ruta, explora el directorio actual. Ambos abren un prompt interactivo: escribe una pregunta y pulsa Enter. **Se sale con Enter en una línea vacía.** Cada llamada a una herramienta se imprime con el formato `-> nombre({args})`.

### Servidor MCP

Requiere `uv` y Node.js/npm para ejecutar el MCP Inspector. Desde la raíz del proyecto, inicia el servidor con:

```bash
uv run mcp dev mcp-agent-local/mcp_server.py
```

Por defecto, explora la raíz del proyecto. Define `REPO_ROOT` para permitirle explorar otro repositorio.

Para depurar el agente manual en VS Code, abre [agent_manual.py](agent_manual.py), marca un punto de parada en `run_agent()` y lanza **Depurar agente-repo-explorer** desde **Run and Debug**.

## Demo

Pregunta: `¿qué hace este proyecto?`, ejecutada sobre este mismo repositorio.

> **TODO:** pegar aquí la salida real de cada agente. No se pudo ejecutar al preparar esta rama: la clave de `.env` fue rechazada por la API (401 `invalid x-api-key`). Con una clave válida:
>
> ```bash
> python agent_manual.py .
> python agent_langgraph.py .
> ```
>
> Pegar la salida tal cual salió, con sus `-> tool(...)`. Se puede recortar marcando los cortes con `[...]`.

### Agente manual

```text
TODO: salida real de `python agent_manual.py .`
```

### Agente con LangGraph

```text
TODO: salida real de `python agent_langgraph.py .`
```

## Cómo funciona

```
Pregunta -> Claude -> ¿pide herramienta? -- sí --> tu código la ejecuta
              ^                                          |
              |______________ tool_result _______________|
                         no -> respuesta final
```

- **Loop:** se repite mientras el modelo pida herramientas. Cuando responde con texto, termina.
- **Memoria:** la API no guarda estado, así que el historial completo se reenvía en cada vuelta. Cada pregunta empieza con un historial nuevo.
- **Herramientas:** las ejecuta el código, no el modelo. Eso permite controlar permisos y límites.

### Herramientas

| Herramienta | Qué hace |
|---|---|
| `list_files` | Lista el contenido de un directorio del repo |
| `read_file` | Lee un archivo (truncado a 20.000 caracteres) |
| `search_text` | Busca texto literal en todo el repo (máx. 50 resultados) |

Las implementaciones viven en `agent_manual.py`; `tools.py` las envuelve como herramientas de LangChain para el agente de LangGraph.

### Decisiones de diseño y seguridad

- Las rutas se restringen al repo explorado (`safe_path`), así que el agente no puede leer archivos fuera de él.
- Los errores de las herramientas se devuelven al modelo para que pueda corregirse (en ambas implementaciones).
- Hay un límite de iteraciones en las dos versiones, con un mensaje claro al alcanzarlo.
- `search_text` ignora `.git`, `.venv`, `node_modules` y `__pycache__`.
- Solo lectura: el agente no modifica archivos.

## Manual vs LangGraph

| Aspecto | `agent_manual.py` | `agent_langgraph.py` |
|---|---|---|
| Loop | `for _ in range(MAX_ITERATIONS)` escrito a mano en `run_agent()` | Aristas del grafo: `agent -> tools -> agent` |
| Decisión de usar herramienta | `resp.stop_reason != "tool_use"` termina el loop | `tools_condition` enruta a `tools` o a `__end__` según haya `tool_calls` |
| Ejecución de herramientas | `run_tool()` despacha por nombre | `ToolNode(tools)` |
| Estado | Lista local `messages`, la modifica el código | `MessagesState`, lo actualizan los nodos (sin checkpointer) |
| Cliente del modelo | SDK `anthropic`: `client.messages.create(...)`; los schemas de herramientas son dicts escritos a mano | `ChatAnthropic(...).bind_tools(tools)`; los schemas salen de `@tool` |
| Límite de iteraciones | `MAX_ITERATIONS = 10`: hasta 10 llamadas al modelo | `recursion_limit=25`: cuenta **pasos del grafo** (`agent` y `tools` cuentan cada uno). Con un modelo que siempre pide herramienta equivale a 13 llamadas al modelo, no a 25 ni a 10 |
| Al alcanzar el límite | Devuelve un mensaje | Se captura `GraphRecursionError` y se devuelve un mensaje |
| Manejo de errores de herramientas | `run_tool()` atrapa excepciones y devuelve `is_error: True` | `ToolNode(tools, handle_tool_errors=True)` devuelve un `ToolMessage` con `status="error"`. Sin esa opción, un archivo inexistente corta el grafo con `FileNotFoundError` |
| `max_tokens` | 2048 (`MAX_TOKENS` en `agent_system.py`) | 2048 (el mismo valor) |
| Líneas de código | `agent_manual.py`: 110 (incluye `safe_path`, schemas y las tres herramientas) | `agent_langgraph.py`: 62 + `tools.py`: 22 (las implementaciones siguen en `agent_manual.py`) |

Los dos comparten `agent_system.py` (prompt, modelo y `MAX_TOKENS`, 11 líneas).

### Diagrama del grafo

Generado con `python draw_graph_mermaid.py` (`graph.get_graph().draw_mermaid()`):

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	agent(agent)
	tools(tools)
	__end__([<p>__end__</p>]):::last
	__start__ --> agent;
	agent -.-> __end__;
	agent -.-> tools;
	tools --> agent;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## Documentación

- [Agente manual y LangGraph](docs/agente-manual-vs-langgraph.md): explica cómo se implementó el mismo agente con ambos enfoques.
- [Generador del diagrama Mermaid](draw_graph_mermaid.py): imprime el grafo actual.

## Limitaciones conocidas

- `search_text` busca texto literal, no entiende sinónimos ni semántica.
- Solo lectura: no modifica archivos.
- Sin evaluación automática todavía.

## Próximos pasos

- [ ] Conjunto de preguntas de prueba con respuestas esperadas (evals)
- [ ] Búsqueda más tolerante (insensible a mayúsculas, regex)
- [ ] Herramienta `tree` para ver la estructura completa de una vez
- [x] Reimplementación con LangGraph para comparar

## Aprendizajes

**Clase 1.** Compara workflows (pasos definidos por código) con agentes (el modelo decide los pasos) y aplica el principio de empezar simple.

**Clase 2** *(borrador para revisar)*. LangGraph resuelve el andamiaje del agente: el estado de la conversación, el ruteo entre modelo y herramientas y la ejecución de las herramientas quedan declarados como nodos y aristas en vez de un `for` con ifs. A cambio oculta detalles que en la versión manual se ven: el límite se mide en pasos del grafo y no en vueltas del modelo, y un error de herramienta corta todo el grafo salvo que se configure `ToolNode`. Haberlo escrito primero a mano fue lo que permitió notar esas diferencias.
