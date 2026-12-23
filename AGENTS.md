# Guía de instalación y operación para el agente

## Objetivo y límites

Prepara una demo bajo demanda en el computador de quien ya accede a la subcuenta compartida de GoHighLevel (GHL). El recorrido es Conversation AI → HTTPS de ngrok → servidor MCP local → respuesta al agente. La simulación responde localmente. El modo real usa ADRES y RUAF desde la conexión del equipo. No necesitas Oracle, Google Cloud, proxy, datos del equipo anterior ni una API key de GHL.

Trabaja con la sesión propia del operador. Nunca pidas contraseñas, códigos 2FA ni archivos de otro equipo. El acceso compartido no autoriza modificar producción. No cambies el prompt, la base de conocimiento, los canales, los flujos ni el agente principal. No publiques ni pegues en el chat secretos, capturas, documentos, resultados, identificadores de cuenta o URLs del túnel.

## Preparación local

1. Confirma el sistema, la arquitectura, la carpeta privada de trabajo y la disponibilidad del puerto 8765. Usa Terminal en macOS/Linux o PowerShell en Windows. Evita carpetas sincronizadas y equipos compartidos. Ejecuta como usuario normal. Si hay otra instancia en el puerto, déjala intacta y elige, por ejemplo, 8766 en ambos procesos con `--port 8766` en el servidor y `ngrok http 8766 --inspect=false`.
2. Comprueba `git --version`, `uv --version` y `ngrok version`. Si faltan, instala [Git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/getting-started/installation/) y [ngrok](https://dashboard.ngrok.com/get-started/setup) para la plataforma detectada. Abre otra terminal para actualizar el PATH. El operador configura su propio authtoken de ngrok en privado siguiendo su panel. Verifica con `ngrok config check`. Esa credencial es distinta de la clave MCP.
3. Si ya estás en el repositorio, no vuelvas a clonarlo. De lo contrario, copia la URL HTTPS de **Code** en GitHub, ejecuta `git clone URL_COPIADA` y entra con `cd miplanilla-mcp-demo`. Con ZIP, descomprime y entra en la carpeta que contiene pyproject.toml. Prefiere Git para actualizar.
4. Ejecuta el bloque del [README](README.md#arranque-rápido). Usa Python 3.12 y el entorno .venv gestionado por uv. Conserva uv.lock. Si no hay una distribución compatible de OCR, comprueba Python y arquitectura antes de cambiar versiones. Evita instalar paquetes globalmente.
5. Comprueba el mensaje de modo DEMO y que el proceso siga activo. En el primer arranque se crea .env.mcp en la carpeta actual. Es una sola clave, sin prefijo. El operador debe abrirla localmente en un editor privado, copiar el valor exclusivamente al campo secreto de GHL y limpiar el portapapeles. No lo imprimas. Restringe la carpeta a su cuenta. Si se expone, cierra el túnel, detén el servidor, elimina solo esa clave con permiso, reinicia y actualiza el encabezado.
6. En otra terminal, desde la misma carpeta, ejecuta `uv run --locked python verificar.py`. Si cambiaste el puerto, añade `--port 8766` con el puerto elegido. La comprobación exige 403 sin clave, inicializa MCP con la clave y valida ambas simulaciones. Solo ejecútala contra tu propio proceso recién iniciado. Si falla, no abras el túnel.
7. Desde la segunda terminal ejecuta `ngrok http 8765 --inspect=false`. Mantén ambas ventanas abiertas y evita la suspensión del equipo. No abras puertos en el router. Usa el HTTPS de esta sesión y añade /mcp una sola vez.

## Conexión en la cuenta compartida

1. Confirma con el operador la subcuenta y el bot de pruebas. Abre **AI Agents → Conversation AI** y el bot basado en prompt. Usa uno aislado sin canales activos. Si solo hay un bot en vivo, detente antes de guardar cambios y acuerda una ventana o una copia de pruebas. Evita herramientas duplicadas con el mismo nombre. Conserva en privado la configuración anterior para restaurarla. Si no puedes recuperar su secreto, no la reemplaces.
2. En **MCP Servers → Connect MCP Server → + Add custom MCP** usa el nombre “Miplanilla demo local”, URL `https://DOMINIO-DE-TU-TUNEL/mcp`, **Advanced → Auth method → Header**, nombre `X-MCP-Key` y valor de .env.mcp, sin comillas ni Bearer. Si falta esa opción, revisa permisos y [la guía de HighLevel](https://help.gohighlevel.com/support/solutions/articles/155000009291-how-to-connect-and-use-mcp-servers-in-conversation-ai). No retires la autenticación.
3. Con autorización para guardar en el bot de prueba, pulsa **Add MCP**. Habilita únicamente `consultar_adres` y `consultar_ruaf`. Si pide instrucciones para el conector, usa estos textos en sus campos, dejando intacto el prompt general.

**When should this MCP be used?**

> En esta simulación usa consultar_adres para EPS y consultar_ruaf para pensión, ARL o caja. Solo CC 00000000 y fecha ficticia 01/01/2000 para RUAF. Nunca solicites datos reales.

**What to say after using this MCP server?**

> Repite resumen_para_cliente completo, incluida la palabra Simulación. Si falta, sigue instruccion_para_agente. Nunca inventes afiliaciones ni cotices con estos datos.

4. En **Test your agent** usa los dos mensajes del README en conversaciones de prueba independientes. Confirma en **Agent Logs** la herramienta correcta y su ejecución. ADRES debe devolver EPS Ejemplo y RUAF debe incluir Pensión Demo, ARL Demo y Caja Demo. Ambas respuestas deben indicar simulación. Si el agente responde sin llamar a la herramienta, revisa su activación y las instrucciones del conector. No envíes mensajes a contactos.
5. Al terminar, desconecta solo el conector de prueba y restaura cualquier configuración acordada. Verifica que el agente original conserva sus herramientas. Cierra ngrok y luego el servidor con Ctrl+C. Para repetir, arranca ambos desde la misma carpeta y verifica dominio, puerto y modo antes de reconectar.

## Consultas externas opcionales

Solo para una prueba supervisada con permiso explícito del titular y del responsable de la cuenta, tras confirmar que los portales permiten el uso previsto y su automatización. RUAF automatiza la aceptación de condiciones del portal. Revisa esas condiciones personalmente antes de activarlo. Si no hay permiso, conserva la simulación. La marca de autorización de la herramienta no verifica la identidad. No uses esto como servicio público de producción.

1. Detén la demo y desconecta su túnel. Ejecuta `uv run --locked playwright install chromium` para el navegador de RUAF. En Linux revisa las bibliotecas que indique Playwright. ADRES usa HTTP y OCR. Ambos dependen de la disponibilidad y los formularios de terceros.
2. Arranca `uv run --locked miplanilla-mcp --real` y confirma **Modo REAL**. Reconecta solo en un entorno de pruebas autorizado. En las instrucciones de uso del conector sustituye el texto de simulación por “Solo con consentimiento explícito del titular, envía autorizacion_cliente=true y los datos que escribió. ADRES para EPS y RUAF para afiliaciones completas. Si falta consentimiento, detente.” En la respuesta pide repetir solo el resumen o seguir la instrucción ante error. Vuelve a los textos de simulación al finalizar.
3. Usa tipo y número exactos, nunca los inventes. RUAF necesita además fecha de expedición DD/MM/AAAA. Si se ofrece nombre, se contrasta parcialmente. Un desacuerdo bloquea el resumen. Si RUAF devuelve en_proceso, reintenta con los mismos datos cuando el usuario vuelva a escribir. Conserva resultados en memoria durante la sesión con limpieza al recibir nuevas consultas después de 30 minutos. Detén el proceso al terminar. GHL y el proveedor del túnel pueden procesar datos fuera del equipo.
4. Si el sitio falla, no interpretes el error como falta de afiliación. Comprueba acceso normal desde la conexión local y detén la prueba si hay restricciones. No hay garantía de tiempos ni disponibilidad. No envíes documentos a soporte.

## Diagnóstico y actualización

- **403** sin clave es esperado. Si ocurre en GHL, comprueba Header y valor, sin espacios. El servidor rechaza peticiones con Origin de navegador. **404** con clave suele indicar una ruta equivocada. **502** indica que debes verificar el proceso y el puerto del túnel.
- Si cambia la URL de ngrok, actualiza solo la conexión de pruebas autorizada. Si falta Chromium, repite su instalación con el mismo uv y entorno.
- Para actualizar una instalación Git limpia, cierra la demo, revisa `git status --short`, registra `git rev-parse HEAD`, ejecuta `git pull --ff-only` en main, revisa el diff y repite sincronización, pruebas y arranque. Si hay cambios locales o divergencia, detente y consérvalos. Para volver a una revisión conocida usa `git switch --detach SHA_ANTERIOR` con el árbol limpio y repite la instalación. Regresa con `git switch main`.
- Informa sistema, versión, pruebas, modo, herramientas descubiertas, resultado de cada simulación y cierre. Distingue pruebas locales, conexión GHL y consultas externas. Omite datos privados incluso en errores.

## Instalar o actualizar desde el PR abierto

La rama de este PR es `demo/verificacion-local`. Mientras siga abierto, usa esa rama para disponer del verificador. La descarga predeterminada de main puede no incluirlo. Para trabajar sin Git, entra en la rama del PR y usa Code → Download ZIP. Al actualizar un ZIP, extrae en otra carpeta privada, genera otra clave y actualiza el encabezado del conector de pruebas.

En un clon Git con origin apuntando al repositorio público, comprueba primero que no haya cambios locales. Ejecuta los comandos de uno en uno. Si alguno falla, no sigas.

```sh
git status --short
git fetch origin
git switch demo/verificacion-local
git rev-parse HEAD
git pull --ff-only origin demo/verificacion-local
uv sync --locked
uv run --locked pytest -q
uv run --locked miplanilla-mcp
```

Revisa los cambios antes de ejecutar código nuevo. Desde la segunda terminal repite el verificador y las dos pruebas de GHL. Cuando el PR esté integrado, vuelve a main y sigue la actualización normal.

Para proponer mejoras al mismo PR necesitas permiso de escritura en su rama de origen. Confirma en GitHub que sigue abierto y que la rama coincide. Actualiza primero, modifica solo archivos necesarios, ejecuta las pruebas, revisa `git diff` y prepara archivos individuales con `git add RUTA`. Revisa `git diff --cached` en busca de credenciales y datos personales. Con autorización expresa, crea el commit y ejecuta `git push origin HEAD:demo/verificacion-local`. Comprueba el último commit en el PR. Nunca fuerces el envío. El acceso a GHL no concede permisos en GitHub. Sin acceso de escritura, entrega el parche revisado al responsable.
