"""Reglas anti-alucinación del servidor, sin red (los consultores se reemplazan por resultados fijos)."""

from miplanilla_mcp import server as s

ADRES_OK = {
    "estado_consulta": "exito", "fuente": "ADRES",
    "datos": {"nombres": "JUAN CARLOS", "apellidos": "PEREZ GOMEZ", "afiliaciones": [
        {"estado": "RETIRADO", "entidad": "EPS VIEJA", "regimen": "SUBSIDIADO"},
        {"estado": "ACTIVO", "entidad": "EPS EJEMPLO S.A.", "regimen": "CONTRIBUTIVO",
         "fecha_afiliacion_efectiva": "01/01/2020", "tipo_afiliado": "COTIZANTE"}]},
}


def test_nombre_coincide_sin_tildes_ni_orden():
    assert s.nombre_coincide("juan pérez", "JUAN CARLOS", "PEREZ GOMEZ")
    assert s.nombre_coincide("Pérez Gómez Juan", "JUAN CARLOS", "PEREZ GOMEZ")


def test_nombre_no_coincide_si_falta_apellido_o_es_otra_persona():
    assert not s.nombre_coincide("juan", "JUAN CARLOS", "PEREZ GOMEZ")
    assert not s.nombre_coincide("maria lopez", "JUAN CARLOS", "PEREZ GOMEZ")


def test_respuesta_exito_solo_trae_resumen_de_afiliacion_activa():
    r = s._respuesta(ADRES_OK, "Juan Perez", s.resumen_adres)
    assert r["estado_consulta"] == "exito"
    assert "EPS EJEMPLO S.A." in r["resumen_para_cliente"] and "EPS VIEJA" not in r["resumen_para_cliente"]
    assert "datos" not in r  # el agente nunca recibe datos crudos


def test_otra_persona_no_revela_nada():
    r = s._respuesta(ADRES_OK, "Maria Lopez", s.resumen_adres)
    assert r == {"estado_consulta": "nombre_no_coincide", "fuente": "ADRES",
                 "instruccion_para_agente": s.INSTRUCCIONES["nombre_no_coincide"]}


def test_pagina_caida_no_inventa():
    r = s._respuesta({"estado_consulta": "pagina_caida", "fuente": "ADRES", "datos": None}, "Juan Perez", s.resumen_adres)
    assert "resumen_para_cliente" not in r and "no responde" in r["instruccion_para_agente"]


def test_resumen_ruaf_distingue_vacio_de_ilegible():
    datos = {"nombres": "JUAN", "apellidos": "PEREZ",
             "salud": [{"administradora": "EPS EJEMPLO", "estado_afiliacion": "ACTIVO"}],
             "pension": [], "riesgos_laborales": None, "compensacion_familiar": []}
    t = s.resumen_ruaf(datos)
    assert "Salud: EPS EJEMPLO (activo)" in t
    assert "Pensión: sin afiliación registrada" in t
    assert "Riesgos laborales (ARL): no se pudo leer" in t


def test_consulta_lenta_sigue_en_segundo_plano_y_se_reutiliza(monkeypatch):
    import time
    import anyio
    monkeypatch.setattr(s, "ESPERA_MAX_S", 0.2)
    llamadas = []

    def lenta(x):
        llamadas.append(x)
        time.sleep(0.5)
        return {"estado_consulta": "exito", "valor": x}

    clave = ("TEST", "lenta")
    assert anyio.run(s._consulta_en_segundo_plano, clave, lenta, 1) is None  # GHL no espera: en_proceso
    time.sleep(0.5)
    assert anyio.run(s._consulta_en_segundo_plano, clave, lenta, 1)["valor"] == 1  # ya quedó guardada
    assert llamadas == [1]  # el reintento no lanzó otra consulta al sitio


def test_respuesta_definitiva_se_guarda_y_fallo_temporal_se_reintenta():
    import anyio
    llamadas = []

    def sitio(estado):
        llamadas.append(estado)
        return {"estado_consulta": estado}

    for estado, esperadas in (("dato_invalido", 1), ("captcha_fallido", 2)):
        llamadas.clear()
        clave = ("TEST", estado)
        anyio.run(s._consulta_en_segundo_plano, clave, sitio, estado)
        anyio.run(s._consulta_en_segundo_plano, clave, sitio, estado)
        assert len(llamadas) == esperadas, estado


def test_sin_nombre_consulta_igual():
    assert s._respuesta(ADRES_OK, "", s.resumen_adres)["estado_consulta"] == "exito"
