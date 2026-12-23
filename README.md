# Miplanilla · demo local para GoHighLevel

Servidor MCP de Conversation AI con dos herramientas de afiliación en Colombia. ADRES resume la EPS. RUAF resume salud, pensión, riesgos laborales y caja de compensación. La demo usa datos ficticios por defecto y funciona mientras el computador y el túnel estén encendidos.

**Para el agente instalador** — lee [AGENTS.md](AGENTS.md) antes de conectar la cuenta compartida. Usa una carpeta privada y credenciales propias. Nunca publiques datos de consultas ni la clave local.

## Arranque rápido

Instala [uv](https://docs.astral.sh/uv/getting-started/installation/) y [ngrok](https://dashboard.ngrok.com/get-started/setup) con tu cuenta. En la raíz del repositorio, en PowerShell o Terminal, ejecuta cada línea y detente ante cualquier error.

```sh
uv python install 3.12
uv sync --locked
uv run --locked pytest -q
uv run --locked miplanilla-mcp
```

Antes de abrir el túnel, en otra terminal desde la misma carpeta ejecuta `uv run --locked python verificar.py`. Espera OK para ambas herramientas y la autenticación. Si falla, revisa [el diagnóstico](AGENTS.md#diagnóstico-y-actualización).

Luego abre el túnel con `ngrok http 8765 --inspect=false`. Usa la URL HTTPS que indique ngrok seguida de `/mcp`. En GoHighLevel selecciona autenticación **Header** con nombre `X-MCP-Key` y valor del archivo privado `.env.mcp` generado en el primer arranque.

En **Test your agent**, prueba «Consulta mi EPS en ADRES con CC 00000000» y después «Consulta RUAF con CC 00000000 expedida el 01/01/2000». Verifica que ambas respuestas digan «Simulación». No conectes la demo a conversaciones de clientes.

Cierra primero la conexión de prueba en GoHighLevel, luego ngrok y el servidor con Ctrl+C en cada terminal. El modo de consulta externa es opcional y exige revisar [las condiciones de uso y los pasos de la guía](AGENTS.md#consultas-externas-opcionales).
