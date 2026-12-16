"""Servidor MCP que le da "manos" al agente de Go High Level: consulta ADRES y RUAF.

Las reglas de uso viven en las descripciones de las herramientas (no se toca el prompt del agente).
Cada respuesta trae `resumen_para_cliente` ya redactado: el agente lo repite, no lo inventa.
"""

import secrets
from pathlib import Path
import uvicorn
import time
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .adres import consultar_adres as _adres
from .ruaf import consultar_ruaf as _ruaf

REAL = False
KEY = Path(".env.mcp")

REGLAS = """REGLAS OBLIGATORIAS (no negociables):
1. En demo usa solo CC 00000000 y fecha 01/01/2000. En modo real requiere autorización explícita del titular antes de consultar y envía autorizacion_cliente=true únicamente si la obtuviste. Nunca uses los datos de simulación en modo real. Respeta siempre una negativa.
2. Usa exactamente los datos que escribió el cliente. Nunca adivines ni completes un número de documento, un nombre o una fecha.
3. Al cliente le dices SOLO el texto de `resumen_para_cliente`, con tus palabras si quieres, sin agregar ni quitar datos. Nunca menciones datos que no estén en ese texto.
4. Si `estado_consulta` no es "exito", sigue `instruccion_para_agente` al pie de la letra. Nunca supongas en qué EPS, ARL, pensión o caja está el cliente.
5. Para cotizar usa la base de conocimiento de siempre; esta herramienta solo verifica, no fija precios."""

TIPOS_DOC = "CC (cédula de ciudadanía), CE (cédula de extranjería), TI (tarjeta de identidad), PA (pasaporte), PT (permiso de protección temporal)"

INSTRUCCIONES = {
    "no_encontrado": "El documento no aparece. Pide al cliente que confirme tipo y número de documento letra por letra. No digas que no está afiliado: solo que no aparece con ese número.",
    "pagina_caida": "El sistema del Gobierno no responde. Dile: 'El sistema del Gobierno no está respondiendo en este momento, lo verifico y te escribo en unos minutos'. No des ningún dato de afiliación.",
    "captcha_fallido": "No se pudo completar la consulta. Dile: 'El sistema del Gobierno no me dejó consultar ahora, lo verifico y te escribo en unos minutos'. No des ningún dato de afiliación.",
    "dato_invalido": "Algún dato no es válido (el tipo o número de documento, o la fecha de expedición). Pide al cliente que te escriba de nuevo su tipo y número de documento tal como aparece en su documento (y, si consultabas RUAF, la fecha de expedición en formato DD/MM/AAAA). Nunca inventes ni supongas un número de documento: úsalo solo si el cliente lo escribió en esta conversación.",
    "nombre_no_coincide": "El documento existe pero NO corresponde al nombre que dio el cliente. No reveles ningún dato. Pide que confirme su número de documento y su nombre completo tal como aparecen en la cédula.",
    "error": "Ocurrió un error técnico. Dile que lo verificas y le escribes en unos minutos. No des ningún dato de afiliación.",
    "en_proceso": "La consulta sigue corriendo (el sistema del Gobierno está lento). Dile: 'Estoy terminando de verificar tu información en el RUAF, te confirmo en un momento'. NO des ningún dato de afiliación. Cuando el cliente vuelva a escribir, llama esta herramienta otra vez con los mismos datos: comprueba el estado nuevamente.",
}

# GHL corta una herramienta a los ~30 s y el RUAF tarda 12-90 s: la consulta sigue en segundo plano
# y se guarda, así la siguiente llamada con los mismos datos responde al instante.
ESPERA_MAX_S = 20
CACHE_S = 30 * 60
_trabajos: dict[tuple, tuple[float, Future]] = {}
_pool = ThreadPoolExecutor(max_workers=2)
# Respuestas reales del sitio: se guardan. Lo demás (captcha, página caída, error) se reintenta.
DEFINITIVOS = {"exito", "no_encontrado", "dato_invalido"}


def _registrar(fuente: str, funcion, *args) -> dict:
    res = funcion(*args)
    return res


async def _consulta_en_segundo_plano(clave: tuple, funcion, *args) -> dict | None:
    """Devuelve el resultado si termina en ESPERA_MAX_S; si no, None y la consulta sigue corriendo."""
    ahora = time.monotonic()
    for k, (t, f) in list(_trabajos.items()):
        if ahora - t > CACHE_S and f.done():
            del _trabajos[k]
    t, fut = _trabajos.get(clave, (0.0, None))
    if fut is None or (fut.done() and fut.result().get("estado_consulta") not in DEFINITIVOS):
        fut = _pool.submit(_registrar, clave[0], funcion, *args)  # un fallo temporal no se guarda: se reintenta
        _trabajos[clave] = (ahora, fut)
    with anyio.move_on_after(ESPERA_MAX_S):
        while not fut.done():
            await anyio.sleep(0.5)
    return fut.result() if fut.done() else None


def _norm(texto: str | None) -> set[str]:
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return {t for t in sin_tildes.upper().replace(",", " ").split() if len(t) > 1}


def nombre_coincide(dicho_por_cliente: str, nombres: str | None, apellidos: str | None) -> bool:
    """Al menos un nombre y un apellido del registro deben estar en lo que dijo el cliente."""
    cliente = _norm(dicho_por_cliente)
    return bool(cliente & _norm(nombres)) and bool(cliente & _norm(apellidos))


def _respuesta(resultado: dict, nombre_completo: str, resumir) -> dict:
    estado = resultado.get("estado_consulta", "error")
    datos = resultado.get("datos") or {}
    if estado == "exito" and nombre_completo.strip() and not nombre_coincide(nombre_completo, datos.get("nombres"), datos.get("apellidos")):
        estado = "nombre_no_coincide"
    if estado != "exito":
        return {"estado_consulta": estado, "fuente": resultado.get("fuente"),
                "instruccion_para_agente": INSTRUCCIONES.get(estado, INSTRUCCIONES["error"])}
    return {"estado_consulta": "exito", "fuente": resultado.get("fuente"),
            "resumen_para_cliente": resumir(datos),
            "instruccion_para_agente": "Comparte el resumen con el cliente y continúa la asesoría. No agregues datos que no estén en el resumen."}


def resumen_adres(datos: dict) -> str:
    afiliaciones = datos.get("afiliaciones") or []
    activas = [a for a in afiliaciones if (a.get("estado") or "").upper().startswith("ACTIVO")]
    nombre = (datos.get("nombres") or "").title()
    if not afiliaciones:
        return f"{nombre}, en el ADRES no aparece ninguna afiliación en salud registrada con tu documento."
    partes = []
    for a in activas or afiliaciones[:1]:
        frase = f"estás {(a.get('estado') or 'sin estado').lower()} en {a.get('entidad') or 'una EPS sin nombre registrado'}"
        if a.get("regimen"):
            frase += f", régimen {a['regimen'].lower()}"
        if a.get("tipo_afiliado"):
            frase += f", como afiliado {a['tipo_afiliado'].lower()}"
        if a.get("fecha_afiliacion_efectiva"):
            frase += f", desde el {a['fecha_afiliacion_efectiva']}"
        partes.append(frase)
    return f"{nombre}, según el ADRES " + "; además ".join(partes) + "."


def _primera_entidad(filas: list | None) -> str | None:
    """Toma la administradora de la primera fila activa (o la primera) de una sección del RUAF."""
    if not filas:
        return None
    activas = [f for f in filas if any("ACTIV" in str(v).upper() and "INACTIV" not in str(v).upper() for v in f.values())]
    fila = (activas or filas)[0]
    for clave, valor in fila.items():
        if valor and any(p in clave.lower() for p in ("administradora", "entidad", "nombre_administradora", "eps", "arl", "afp", "caja")):
            estado = next((v for k, v in fila.items() if "estado" in k.lower() and v), None)
            return f"{valor}" + (f" ({str(estado).lower()})" if estado else "")
    return None


def resumen_ruaf(datos: dict) -> str:
    nombre = (datos.get("nombres") or "").title()
    secciones = [("Salud", "salud"), ("Pensión", "pension"), ("Riesgos laborales (ARL)", "riesgos_laborales"),
                 ("Caja de compensación", "compensacion_familiar")]
    lineas = []
    for titulo, clave in secciones:
        filas = datos.get(clave)
        if filas is None:
            lineas.append(f"{titulo}: no se pudo leer")
        elif not filas:
            lineas.append(f"{titulo}: sin afiliación registrada")
        else:
            lineas.append(f"{titulo}: {_primera_entidad(filas) or 'registrada'}")
    return f"{nombre}, según el RUAF: " + "; ".join(lineas) + "."


DENEGADO = {"estado_consulta": "sin_autorizacion", "instruccion_para_agente": "Detén la consulta. Requiere autorización expresa del titular."}


def demo(fuente, tipo, numero, fecha):
    if tipo.upper() != "CC" or numero != "00000000" or (fuente == "RUAF" and fecha != "01/01/2000"):
        return {"estado_consulta": "dato_invalido", "fuente": fuente,
                "instruccion_para_agente": "Simulación. Usa solo CC 00000000 y fecha 01/01/2000. No pidas datos reales."}
    texto = "EPS Ejemplo activa" if fuente == "ADRES" else "EPS Ejemplo activa, Pensión Demo, ARL Demo y Caja Demo"
    return {"estado_consulta": "exito", "fuente": fuente,
            "resumen_para_cliente": f"Simulación {fuente} con datos ficticios. {texto}.",
            "instruccion_para_agente": "Repite el resumen completo, incluida la advertencia de simulación."}


mcp = MCPServer(
    name="miplanilla-verificacion",
    instructions="Verificación de afiliación a seguridad social en Colombia (ADRES y RUAF). " + REGLAS,
)


@mcp.tool(description=f"""Consulta en el ADRES (BDUA) el estado de afiliación en SALUD (EPS) de una persona en Colombia: si está activa, en qué EPS, régimen (contributivo/subsidiado) y tipo de afiliado. Úsala cuando el cliente no sabe en qué EPS está o para verificar su estado antes de cotizar. Solo necesita el número de documento. Puede tardar hasta 1 minuto: avisa al cliente "dame un momento, ya lo verifico".
Tipos de documento: {TIPOS_DOC}.
{REGLAS}""")
async def consultar_adres(numero_documento: str, tipo_documento: str = "CC", nombre_completo: str = "",
                          autorizacion_cliente: bool = False) -> dict:
    """
    tipo_documento: CC (por defecto), CE, TI, PA o PT.
    numero_documento: solo números, tal como lo escribió el cliente.
    nombre_completo: nombre y apellidos tal como los escribió el cliente Opcional: si se da, se verifica que el documento sea suyo.
    autorizacion_cliente: true solo con autorización explícita del titular.
    """
    numero = numero_documento.strip()
    if not REAL:
        return demo("ADRES", tipo_documento, numero, "")
    if not autorizacion_cliente or numero == "00000000":
        return dict(DENEGADO)
    res = await anyio.to_thread.run_sync(_adres, tipo_documento.strip().upper(), numero)
    return _respuesta(res, nombre_completo, resumen_adres)


@mcp.tool(description=f"""Consulta en el RUAF (SISPRO) toda la seguridad social de una persona en Colombia: salud (EPS), pensión, riesgos laborales (ARL) y caja de compensación. Úsala cuando el cliente va a pagar pensión, ARL o caja, o para verificar todo antes de cotizar. Necesita el número de documento Y la fecha de expedición del documento: pídesela al cliente para que la ESCRIBA (formato DD/MM/AAAA); nunca la supongas. Puede tardar hasta 1 minuto y medio: avisa al cliente "dame un momento, ya lo verifico".
Tipos de documento: {TIPOS_DOC}.
{REGLAS}""")
async def consultar_ruaf(numero_documento: str, fecha_expedicion: str, tipo_documento: str = "CC",
                         nombre_completo: str = "", autorizacion_cliente: bool = False) -> dict:
    """
    tipo_documento: CC (por defecto), CE, TI, PA o PT.
    numero_documento: solo números, tal como lo escribió el cliente.
    fecha_expedicion: fecha de expedición del documento escrita por el cliente, formato DD/MM/AAAA.
    nombre_completo: opcional; nombre y apellidos tal como los escribió el cliente.
    autorizacion_cliente: true solo con autorización explícita del titular.
    """
    numero = numero_documento.strip()
    if not REAL:
        return demo("RUAF", tipo_documento, numero, fecha_expedicion)
    if not autorizacion_cliente or numero == "00000000":
        return dict(DENEGADO)
    tipo, fecha = tipo_documento.strip().upper(), fecha_expedicion.strip()
    res = await _consulta_en_segundo_plano(("RUAF", tipo, numero, fecha), _ruaf, tipo, numero, fecha)
    if res is None:
        return {"estado_consulta": "en_proceso", "fuente": "RUAF", "instruccion_para_agente": INSTRUCCIONES["en_proceso"]}
    return _respuesta(res, nombre_completo, resumen_ruaf)


def app_con_clave(token):
    app = mcp.streamable_http_app(
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def protegido(scope, receive, send):
        if scope["type"] == "http":
            from starlette.responses import Response
            headers = dict(scope["headers"])
            if b"origin" in headers or not secrets.compare_digest(headers.get(b"x-mcp-key", b""), token.encode()):
                return await Response(status_code=403)(scope, receive, send)
        await app(scope, receive, send)

    return protegido


def main():
    import argparse
    import os
    global REAL
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="Activa consultas externas autorizadas")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    REAL = args.real
    if not KEY.exists():
        with os.fdopen(os.open(KEY, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(32))
    token = KEY.read_text().strip()
    if len(token) < 32 or not token.isascii():
        raise SystemExit("Clave local inválida. Renueva .env.mcp y actualiza el encabezado en GHL.")
    print("Modo REAL" if REAL else "Modo DEMO (datos ficticios)", flush=True)
    uvicorn.run(app_con_clave(token), host="127.0.0.1", port=args.port, access_log=False, log_level="warning")
