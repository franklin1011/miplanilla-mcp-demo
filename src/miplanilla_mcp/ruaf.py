"""Consulta del RUAF (SISPRO) con captcha resuelto por ddddocr.

Con httpx el sitio (detrás de FortiWeb) rechaza siempre el captcha aunque el texto sea correcto;
con Playwright (chromium headless) sí lo acepta, por eso se usa navegador.
Requiere `uv run playwright install chromium` una vez en la máquina.
"""

import re
import threading
import time
import unicodedata
from datetime import datetime

from bs4 import BeautifulSoup

BASE = "https://ruaf.sispro.gov.co/"
MAX_CAPTCHAS = 8  # el sitio acepta ~1 de cada 3 respuestas correctas
DEADLINE_S = 100
ESPERA_CAPTCHA_S = 10.0  # 11/12/2026: con 4 s el sitio aceptó 1 de 33 captchas bien leídos; con 10 s, 4 de 4


def _res(estado, detalle, datos=None):
    return {"estado_consulta": estado, "fuente": "RUAF", "datos": datos, "detalle": detalle}


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def consultar_ruaf(tipo_doc: str, numero: str, fecha_expedicion: str) -> dict:
    tipo = (tipo_doc or "").strip().upper()
    numero = re.sub(r"[\s.]", "", numero or "")
    if not re.fullmatch(r"[A-Z]{2}", tipo):
        return _res("dato_invalido", f"tipo de documento inválido: {tipo_doc!r}")
    if not re.fullmatch(r"[0-9A-Za-z]{3,20}", numero):
        return _res("dato_invalido", "número de documento inválido")
    fecha = (fecha_expedicion or "").strip()
    try:
        if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", fecha):
            raise ValueError
        f = datetime.strptime(fecha, "%d/%m/%Y")
        if not (1945 <= f.year and f <= datetime.now()):
            raise ValueError
    except ValueError:
        return _res("dato_invalido", f"fecha de expedición inválida: {fecha_expedicion!r} (DD/MM/AAAA)")
    # Playwright sync no corre dentro de un event loop asyncio (p. ej. el servidor MCP): va en su propio hilo,
    # daemon para que un navegador colgado (pasó una vez en pruebas) no bloquee la respuesta ni la salida.
    salida = []

    def correr():
        try:
            salida.append(_consultar(tipo, numero, fecha))
        except Exception as e:  # nunca lanzar hacia afuera
            salida.append(_res("error", f"{type(e).__name__}: {e}"[:300]))

    hilo = threading.Thread(target=correr, daemon=True)
    hilo.start()
    hilo.join(DEADLINE_S + 15)
    return salida[0] if salida else _res("pagina_caida", f"sin respuesta en {DEADLINE_S + 15} s")


_ocr = None


def _leer_captcha(img: bytes) -> str:
    global _ocr
    if _ocr is None:
        import ddddocr

        _ocr = ddddocr.DdddOcr(show_ad=False, beta=True)  # beta acertó 5/5 en muestras; el normal confunde L/I, Q/O
    # El captcha es de mayúsculas y dígitos; set_ranges de ddddocr pierde letras, así que se filtra después.
    return re.sub(r"[^A-Z0-9]", "", _ocr.classification(img).upper())


def _consultar(tipo, numero, fecha):
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import sync_playwright

    t0 = time.monotonic()
    log = []
    imgs = {}

    def guardar_img(r):
        if "CaptchaImage.axd" in r.url and r.status == 200:
            imgs[r.url.split("guid=")[-1]] = r.body()

    def filtrar(route):
        # Solo documento y captcha: con menos conexiones en paralelo el navegador reusa el mismo socket
        # y la imagen sale del mismo nodo que la página (si no, da 404 casi siempre).
        rq = route.request
        if rq.resource_type == "document" or "CaptchaImage.axd" in rq.url:
            route.continue_()
        else:
            route.abort()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            pg = browser.new_page()
            pg.set_default_timeout(25000)
            pg.route("**/*", filtrar)
            pg.on("response", guardar_img)
            try:
                r = pg.goto(BASE + "Filtro.aspx")
            except PwError as e:
                return _res("pagina_caida", f"no carga el sitio: {str(e).splitlines()[0]}")
            if r is None or r.status >= 500 or not pg.locator("#MainContent_RadioButtonList1_0").count():
                return _res("pagina_caida", f"HTTP {r.status if r else '?'} o sin formulario de términos (¿mantenimiento?)")
            pg.check("#MainContent_RadioButtonList1_0")
            pg.evaluate("document.getElementById('MainContent_btnEnviar').disabled=false")  # lo habilita un JS bloqueado
            _postback(pg, "#MainContent_btnEnviar")
            t_pagina = time.monotonic()
            if not pg.locator("#ddlTiposDocumentos").count():
                return _res("pagina_caida", f"tras aceptar términos no apareció el formulario ({pg.url})")
            valor = pg.evaluate(
                "t=>{const o=[...document.querySelectorAll('#ddlTiposDocumentos option')].find(o=>o.value.endsWith('|'+t));return o?o.value:null}",
                tipo,
            )
            if not valor:
                return _res("dato_invalido", f"tipo de documento {tipo} no existe en el RUAF")

            while len(log) < MAX_CAPTCHAS and time.monotonic() - t0 < DEADLINE_S:
                src = pg.get_attribute("img[alt=Captcha]", "src") or ""
                img = imgs.get(src.split("guid=")[-1])
                texto = _leer_captcha(img) if img else ""
                if len(texto) != 5:
                    texto = "XXXXX"  # imagen 404 o ilegible: un Verificar fallido trae captcha nuevo
                pg.select_option("#ddlTiposDocumentos", valor)
                pg.fill("#MainContent_txbNumeroIdentificacion", numero)
                pg.fill("#MainContent_datepicker", fecha)  # dice "NO DIGITAR" pero el servidor acepta el texto
                pg.fill("#MainContent_txtCaptcha", texto)
                # Responder demasiado rápido da "Texto Inválido" aunque el texto sea correcto (tiempo mínimo del captcha).
                time.sleep(max(0.0, ESPERA_CAPTCHA_S - (time.monotonic() - t_pagina)))
                _postback(pg, "#MainContent_btnVerify")
                t_pagina = time.monotonic()
                log.append(f"{texto}:{pg.inner_text('#MainContent_lblMessage').strip() or '?'}")
                if pg.is_enabled("#MainContent_btnConsultar"):
                    html = _consultar_click(pg)
                    res = parsear_resultado(html)
                    res["detalle"] += f" | captcha {log} t={time.monotonic() - t0:.1f}s"
                    return res
            return _res("captcha_fallido", f"captcha no resuelto: {log}, t={time.monotonic() - t0:.1f}s")
        except PwError as e:
            caida = "net::" in str(e) or "Timeout" in str(e)
            return _res("pagina_caida" if caida else "error", f"playwright: {str(e).splitlines()[0][:200]} (captcha {log})")
        finally:
            browser.close()


def _consultar_click(pg):
    # Con navigation-wait normal Playwright se cuelga ("scheduled navigations"); se detecta el documento nuevo a mano.
    pg.evaluate("window.__ruafViejo = true")
    paginas = len(pg.context.pages)
    pg.click("#MainContent_btnConsultar", no_wait_after=True)
    for _ in range(80):
        pg.wait_for_timeout(500)
        if len(pg.context.pages) > paginas:  # por si abre ventana nueva
            nueva = pg.context.pages[-1]
            nueva.wait_for_load_state("load")
            return nueva.content()
        try:
            if pg.evaluate("!window.__ruafViejo && document.readyState === 'complete'"):
                return pg.content()
        except Exception:
            pass  # en plena navegación
    raise TimeoutError("Consultar no devolvió página en 40 s")


def _postback(pg, selector):
    with pg.expect_navigation(wait_until="load"):
        pg.click(selector)


_SECCIONES = {
    "afiliacion a salud": "salud",
    "afiliacion a pensiones": "pension",
    "afiliacion a riesgos laborales": "riesgos_laborales",
    "afiliacion a compensacion familiar": "compensacion_familiar",
}


def _llamado(html, funcion):
    return re.search(rf"(?<!function )\b{funcion}\(\)", html) is not None


def parsear_resultado(html: str) -> dict:
    """Convierte la página de resultado (reporte SSRS o diálogo de aviso) al dict del contrato."""
    if _llamado(html, "MensajeFecha"):
        return _res("dato_invalido", "fecha de expedición no coincide con la registrada en el RUAF")
    if _llamado(html, "MensajeNoExiste"):
        return _res("no_encontrado", "no existe información con ese tipo y número de documento")
    if _llamado(html, "Mensaje"):
        return _res("no_encontrado", "el RUAF reporta a la persona como fallecida (no muestra afiliaciones)")
    soup = BeautifulSoup(html, "html.parser")
    reporte = soup.find(id=re.compile(r"_oReportDiv$"))
    if reporte is None:
        return _res("error", "la respuesta no trae reporte ni mensaje conocido")

    secciones = {}  # título -> lista de filas, o [] si la página dice que no hay registros
    titulo, cabecera = None, None
    for tr in reporte.find_all("tr"):
        if tr.find("tr"):
            continue
        tds = tr.find_all("td", recursive=False)
        celdas = [" ".join(td.get_text(" ", strip=True).split()) for td in tds]
        textos = [c for c in celdas if c]
        if not textos:
            continue
        nuevo = next((c for c in textos if re.match(r"(AFILIACI|INFORMACI|PENSIONADOS|VINCULACI)", c)), None)
        if nuevo:
            titulo, cabecera = nuevo, None
            secciones.setdefault(titulo, None)
            continue
        if titulo and textos[0].startswith("No se han reportado"):
            secciones[titulo] = []
        elif titulo is None or any(td.get("colspan") for td in tds) or textos[0].startswith("Fecha de Corte"):
            continue
        elif cabecera is None:
            if len(celdas) >= 2 and all(celdas):
                cabecera, secciones[titulo] = celdas, []
        elif len(celdas) == len(cabecera):
            secciones[titulo].append(dict(zip(cabecera, celdas)))

    basica = next((v for k, v in secciones.items() if _norm(k).startswith("informacion basica")), None)
    if not basica:
        return _res("error", "reporte sin INFORMACIÓN BASICA legible")
    b = {_norm(k): v for k, v in basica[0].items()}
    tipo_num = b.get("numero de identificacion", "").split(" ", 1)
    datos = {
        "nombres": " ".join(filter(None, [b.get("primer nombre"), b.get("segundo nombre")])),
        "apellidos": " ".join(filter(None, [b.get("primer apellido"), b.get("segundo apellido")])),
        "tipo_documento": tipo_num[0] if len(tipo_num) == 2 else None,
        "numero_documento": tipo_num[-1],
        "salud": None, "pension": None, "riesgos_laborales": None, "compensacion_familiar": None,
        "otros": {},
    }
    for t, filas in secciones.items():
        clave = _SECCIONES.get(_norm(t))
        if clave:
            datos[clave] = filas
        elif not _norm(t).startswith("informacion basica"):
            datos["otros"][t] = filas
    return _res("exito", "reporte leído", datos)
