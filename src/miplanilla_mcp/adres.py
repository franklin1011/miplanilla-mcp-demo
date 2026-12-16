"""Consulta de afiliación en salud en ADRES (BDUA), resolviendo el captcha numérico de Telerik."""

import collections
import io
import re
import time

import httpx
from bs4 import BeautifulSoup
from PIL import Image, ImageFilter

BASE = "https://aplicaciones.adres.gov.co/bdua_internet/Pages/"
FORM_URL = BASE + "ConsultarAfiliadoWeb.aspx"
MAX_INTENTOS = 6
PRESUPUESTO_S = 55  # tiempo total máximo de la función

# Los values del <select id="tipoDoc"> ya son los códigos cortos; "PPT" es alias común de PT.
TIPOS = {"CC", "TI", "CE", "PA", "RC", "NU", "AS", "MS", "CD", "CN", "SC", "PE", "PT", "PC"}
ALIAS = {"PPT": "PT", "PEP": "PE"}

_ocr = None


def _modelos():
    global _ocr
    if _ocr is None:
        import ddddocr

        _ocr = [ddddocr.DdddOcr(show_ad=False, beta=b) for b in (False, True)]
    return _ocr


def resolver_captcha(jpeg: bytes) -> str | None:
    """5 dígitos. Vota por posición entre 2 modelos x 4 preprocesados; ddddocr suele comerse dígitos."""
    gris = Image.open(io.BytesIO(jpeg)).convert("L")
    variantes = [gris] + [
        gris.point(lambda p, t=t: 0 if p < t else 255).filter(ImageFilter.MedianFilter(3)) for t in (140, 150, 160)
    ]
    lecturas = []
    for modelo in _modelos():
        for v in variantes:
            buf = io.BytesIO()
            v.save(buf, "PNG")
            lecturas.append(re.sub(r"\D", "", modelo.classification(buf.getvalue())))
    cinco = [x for x in lecturas if len(x) == 5]
    if not cinco:
        return None
    return "".join(collections.Counter(x[k] for x in cinco).most_common(1)[0][0] for k in range(5))


def _celda(td) -> str | None:
    t = td.get_text(" ", strip=True)
    return t or None


def parsear_resultado(html: str) -> dict | None:
    """Parsea RespuestaConsulta.aspx. None si no trae la tabla básica (sin registros)."""
    s = BeautifulSoup(html, "html.parser")
    basica = s.find("table", id="GridViewBasica")
    if basica is None:
        return None
    campos = {}
    for tr in basica.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) == 2:
            campos[tds[0].get_text(strip=True).upper()] = _celda(tds[1])
    claves = ["estado", "entidad", "regimen", "fecha_afiliacion_efectiva", "fecha_finalizacion_afiliacion", "tipo_afiliado"]
    afiliaciones = []
    tabla = s.find("table", id="GridViewAfiliacion")
    for tr in tabla.find_all("tr") if tabla else []:
        tds = tr.find_all("td")
        if len(tds) == len(claves):
            afiliaciones.append(dict(zip(claves, map(_celda, tds))))
    return {
        "nombres": campos.get("NOMBRES"),
        "apellidos": campos.get("APELLIDOS"),
        "tipo_documento": campos.get("TIPO DE IDENTIFICACIÓN"),
        "numero_documento": campos.get("NÚMERO DE IDENTIFICACION"),
        "departamento": campos.get("DEPARTAMENTO"),
        "municipio": campos.get("MUNICIPIO"),
        "afiliaciones": afiliaciones,
    }


def _texto_no_encontrado(html: str) -> str | None:
    s = BeautifulSoup(html, "html.parser")
    for sel in ("#lblError", "#Error", "#divInfo", "body"):
        el = s.select_one(sel)
        if el:
            t = " ".join(el.get_text(" ", strip=True).split())
            if re.search(r"no se encuentra|no existe|no registra|no hay|no se encontr", t, re.I):
                return t[:200]
    return None


def _resultado(estado: str, detalle: str, datos: dict | None = None) -> dict:
    return {"estado_consulta": estado, "fuente": "ADRES", "datos": datos, "detalle": detalle}


def _caida(r: httpx.Response) -> bool:
    return r.status_code >= 500 or re.search(r"mantenimiento|Service Unavailable|Bad Gateway", r.text[:3000], re.I) is not None


def _consultar(tipo: str, numero: str) -> dict:
    inicio = time.monotonic()
    with httpx.Client(
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"},
        timeout=httpx.Timeout(15, connect=10),
        follow_redirects=True,
    ) as c:
        for intento in range(1, MAX_INTENTOS + 1):
            if intento > 1:
                if time.monotonic() - inicio > PRESUPUESTO_S - 10:
                    return _resultado("captcha_fallido", f"sin tiempo tras {intento - 1} intentos de captcha")
                time.sleep(2.5)
            r = c.get(FORM_URL)
            if _caida(r):
                return _resultado("pagina_caida", f"GET formulario HTTP {r.status_code}")
            s = BeautifulSoup(r.text, "html.parser")
            img = s.select_one("#Capcha_CaptchaImageUP")
            if img is None:
                return _resultado("pagina_caida", "formulario sin captcha (¿cambió la página?)")
            campos = {i["name"]: i.get("value", "") for i in s.select("input[type=hidden][name]")}
            ir = c.get(httpx.URL(BASE).join(img["src"]))
            if ir.status_code != 200:
                return _resultado("pagina_caida", f"imagen captcha HTTP {ir.status_code}")
            codigo = resolver_captcha(ir.content)
            if codigo is None:
                continue  # OCR no leyó 5 dígitos: pedir otra imagen sin gastar un POST
            campos.update(
                {"tipoDoc": tipo, "txtNumDoc": numero, "Capcha$CaptchaTextBox": codigo, "btnConsultar": "Consultar"}
            )
            p = c.post(FORM_URL, data=campos)
            if _caida(p):
                return _resultado("pagina_caida", f"POST HTTP {p.status_code}")
            m = re.search(r"window\.open\('([^']+)'", p.text)
            if m is None:
                ps = BeautifulSoup(p.text, "html.parser")
                val = ps.select_one("#Capcha_ctl00")
                if val is not None and "hidden" not in (val.get("style") or ""):
                    continue  # captcha rechazado
                err = ps.select_one("#Error")
                err_txt = err.get_text(strip=True) if err else ""
                if _texto_no_encontrado(p.text):
                    return _resultado("no_encontrado", err_txt or "sin registros")
                return _resultado("error", f"POST sin resultado: {err_txt or 'respuesta inesperada'}"[:200])
            r2 = c.get(httpx.URL(BASE).join(m.group(1)))
            if _caida(r2):
                return _resultado("pagina_caida", f"resultado HTTP {r2.status_code}")
            datos = parsear_resultado(r2.text)
            seg = time.monotonic() - inicio
            if datos is not None:
                return _resultado("exito", f"ok en intento {intento}, {seg:.1f}s", datos)
            nf = _texto_no_encontrado(r2.text)
            if nf:
                return _resultado("no_encontrado", nf)
            return _resultado("error", "página de resultado sin tabla reconocible")
    return _resultado("captcha_fallido", f"captcha rechazado {MAX_INTENTOS} veces")


def consultar_adres(tipo_doc: str, numero: str) -> dict:
    tipo = (tipo_doc or "").strip().upper()
    tipo = ALIAS.get(tipo, tipo)
    numero = (numero or "").strip().upper()
    if tipo not in TIPOS:
        return _resultado("dato_invalido", f"tipo_doc no soportado: {tipo_doc!r}")
    # Misma validación que el formulario: ^[0-9]{1,14}$|^[A-Z0-9]{8,10}$
    if not re.fullmatch(r"[0-9]{1,14}|[A-Z0-9]{8,10}", numero):
        return _resultado("dato_invalido", "número de documento inválido")
    try:
        return _consultar(tipo, numero)
    except httpx.TimeoutException as e:
        return _resultado("pagina_caida", f"timeout: {type(e).__name__}")
    except httpx.TransportError as e:
        return _resultado("pagina_caida", f"red: {type(e).__name__}: {e}"[:200])
    except Exception as e:  # el contrato exige no lanzar nunca
        return _resultado("error", f"{type(e).__name__}: {e}"[:200])
