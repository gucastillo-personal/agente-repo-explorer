# Agente Repo Explorer

Herramientas de solo lectura para explorar un repositorio local y responder preguntas sobre su código. El proyecto ofrece dos agentes conversacionales y un servidor MCP que expone las mismas herramientas a un cliente.

El proyecto presenta **tres versiones** para explorar un repositorio. Las dos primeras ejecutan un agente conversacional; la tercera expone herramientas para que un cliente MCP las use:

| Archivo | Implementación |
|---|---|
| [agent_manual.py](agent_manual.py) | Hecha a mano con el SDK `anthropic`: el loop, la ejecución de herramientas y el historial los escribe el código. |
| [agent_langgraph.py](agent_langgraph.py) | La misma lógica modelada como grafo de estado con LangGraph. |
| [mcp-agent-local/mcp_server.py](mcp-agent-local/mcp_server.py) | Servidor MCP que expone las herramientas. No tiene loop propio: el cliente MCP decide cuándo invocarlas y gestiona la conversación. |

## Requisitos

- Python 3.10+ (mínimo requerido por las dependencias; probado con 3.13.15 y MCP SDK 2.3.0)
- Una API key de Anthropic

## Instalación

```bash
git clone https://github.com/gucastillo-personal/agente-repo-explorer.git
cd agente-repo-explorer
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY="tu_key"
```

La variable de entorno hay que **exportarla** para ejecutar las versiones manual y LangGraph: el código no carga archivos `.env` (`.env.example` solo documenta el nombre de la variable).

## Uso

```bash
python agent_manual.py /ruta/al/repo
python agent_langgraph.py /ruta/al/repo
```

Si no se indica ruta, las versiones manual y LangGraph exploran el directorio actual. Ambas abren un prompt interactivo: escribe una pregunta y pulsa Enter. **Se sale con Enter en una línea vacía.** Cada llamada a una herramienta se imprime con el formato `-> nombre({args})`.

### Servidor MCP

El servidor expone `list_files`, `read_file` y `search_text` como herramientas MCP. No implementa el loop agente-modelo-herramienta: el cliente MCP, como Claude Code, aporta la conversación y decide cuándo llamar cada herramienta.

Para probarlo con MCP Inspector, desde la raíz del proyecto:

```bash
uv run mcp dev mcp-agent-local/mcp_server.py
```

El Inspector requiere `uv` y Node.js/npm. Para registrar el servidor en Claude Code con alcance de usuario:

```bash
claude mcp add --scope user --transport stdio repo-explorer -- \
  uv --directory /ruta/al/repo run --with-requirements requirements.txt \
  python mcp-agent-local/mcp_server.py
```

La carpeta que explora se elige en este orden: `REPO_ROOT`, luego `CLAUDE_PROJECT_DIR` y, si ninguna está definida, la raíz del proyecto que contiene al servidor. En el registro anterior, `uv --directory` ejecuta desde la carpeta del proyecto indicada.

Las herramientas MCP tienen las mismas funciones: `list_files` lista un directorio, `read_file` lee un archivo (hasta 20.000 caracteres) y `search_text` busca texto literal (hasta 50 resultados).

Para depurar el agente manual en VS Code, abre [agent_manual.py](agent_manual.py), marca un punto de parada en `run_agent()` y lanza **Depurar agente-repo-explorer** desde **Run and Debug**.

## Cómo funciona

Las versiones manual y LangGraph siguen este ciclo:

```
Pregunta -> Claude -> ¿pide herramienta? -- sí --> tu código la ejecuta
              ^                                          |
              |______________ tool_result _______________|
                         no -> respuesta final
```

- **Loop:** se repite mientras el modelo pida herramientas. Cuando responde con texto, termina.
- **Memoria:** la API no guarda estado, así que el historial completo se reenvía en cada vuelta. Cada pregunta empieza con un historial nuevo.
- **Herramientas:** las ejecuta el código, no el modelo. Eso permite controlar permisos y límites.
- En la versión MCP, el cliente controla el loop y llama al servidor mediante el protocolo MCP.

### Herramientas

| Herramienta | Qué hace |
|---|---|
| `list_files` | Lista el contenido de un directorio del repo |
| `read_file` | Lee un archivo (truncado a 20.000 caracteres) |
| `search_text` | Busca texto literal en todo el repo (máx. 50 resultados) |

Las implementaciones viven en `agent_manual.py`; `tools.py` las envuelve como herramientas de LangChain y `mcp-agent-local/mcp_server.py` las expone como herramientas MCP.

### Decisiones de diseño y seguridad

- `safe_path` restringe las rutas al repo explorado y resuelve symlinks antes de comprobarlas; las herramientas rechazan rutas fuera de la raíz.
- La denylist bloquea `.env`, `.env.*`, `.git`, `.claude`, `*.pem`, `*.key`, `credenciales*`, `credentials*`, `secrets*` y `.vscode`. `.env.example` está permitido.
- En el servidor MCP, los errores esperados de ruta se traducen a `ToolError`, para que el cliente reciba un error útil.
- Hay un límite de iteraciones en las dos versiones, con un mensaje claro al alcanzarlo.
- `search_text` ignora `.git`, `.venv`, `node_modules` y `__pycache__`.
- Solo lectura: el agente no modifica archivos.
- Esta protección tiene límites: solo bloquea los patrones enumerados, solo cubre estas tres herramientas y no controla herramientas propias del cliente MCP. No conviene iniciar el servidor desde la carpeta personal, porque ampliaría el alcance de exploración a su contenido.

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
| Líneas de código | `agent_manual.py`: 136 (incluye `safe_path`, schemas y las tres herramientas) | `agent_langgraph.py`: 62 + `tools.py`: 22 (las implementaciones siguen en `agent_manual.py`) |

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

**Clase 2.** LangGraph resuelve el andamiaje del agente: el estado de la conversación, el ruteo entre modelo y herramientas y la ejecución de las herramientas quedan declarados como nodos y aristas en vez de un `for` con ifs. A cambio oculta detalles que en la versión manual se ven: el límite se mide en pasos del grafo y no en vueltas del modelo, y un error de herramienta corta todo el grafo salvo que se configure `ToolNode`. Haberlo escrito primero a mano fue lo que permitió notar esas diferencias.

**Clase 3.** MCP funciona como un puente entre sistemas y agentes: publica herramientas con nombre, descripción y parámetros en un formato estándar que cualquier cliente compatible puede usar. Escribí el servidor una vez y lo usé desde otro proyecto en Claude Code, sin programar el loop. Darle al agente más capacidad de acción exige más cuidado: quien elige los parámetros es un modelo, así que el servidor valida rutas, bloquea archivos sensibles y devuelve errores útiles sin exponer detalles internos. La denylist tiene límites: solo protege lo que está anotado y no cubre las herramientas propias del cliente.
