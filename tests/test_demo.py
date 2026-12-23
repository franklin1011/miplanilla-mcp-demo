import anyio
from miplanilla_mcp import server as s
from miplanilla_mcp import ruaf, adres


def test_entrada_invalida():
    assert ruaf.consultar_ruaf("CC", "000", "31/02/2000")["estado_consulta"] == "dato_invalido"
    assert adres.consultar_adres("XX", "000")["estado_consulta"] == "dato_invalido"


def test_adres_sintetico():
    html = '<table id="GridViewBasica"><tr><td>NOMBRES</td><td>DEMO</td></tr></table>'
    assert adres.parsear_resultado(html)["nombres"] == "DEMO"
    assert adres.parsear_resultado("") is None


def test_ruaf_sintetico():
    html = """<table id="demo_oReportDiv">
    <tr><td>INFORMACIÓN BÁSICA</td></tr>
    <tr><td>Primer nombre</td><td>Primer apellido</td></tr>
    <tr><td>DEMO</td><td>EJEMPLO</td></tr>
    <tr><td>AFILIACIÓN A SALUD</td></tr>
    <tr><td>Administradora</td><td>Estado</td></tr>
    <tr><td>EPS Demo</td><td>Activo</td></tr></table>"""
    assert ruaf.parsear_resultado(html)["datos"]["salud"][0]["Administradora"] == "EPS Demo"
    assert ruaf.parsear_resultado("<script>MensajeFecha()</script>")["estado_consulta"] == "dato_invalido"


def test_real_requiere_autorizacion(monkeypatch):
    monkeypatch.setattr(s, "REAL", True)
    assert anyio.run(s.consultar_adres, "DEMO") == s.DENEGADO
    assert anyio.run(s.consultar_ruaf, "DEMO", "01/01/2000") == s.DENEGADO


def test_mcp():
    import secrets
    key = secrets.token_urlsafe()
    app = s.app_con_clave(key)

    async def check():
        from starlette.testclient import TestClient
        with TestClient(app, base_url="https://demo.invalid") as client:
            assert client.post("/mcp").status_code == 403
            client.headers.update({"X-MCP-Key": key, "Accept": "application/json, text/event-stream"})
            def rpc(method, params):
                r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
                assert r.status_code == 200, r.text
                return r.json()["result"]
            names = {t["name"] for t in rpc("tools/list", {})["tools"]}
            assert names == {"consultar_adres", "consultar_ruaf"}
            for name in sorted(names):
                args = {"numero_documento": "00000000"}
                if name == "consultar_ruaf":
                    args["fecha_expedicion"] = "01/01/2000"
                r = rpc("tools/call", {"name": name, "arguments": args})
                assert not r.get("isError") and "Simulación" in str(r)
    anyio.run(check)


def test_verificador_sin_red(monkeypatch, tmp_path):
    import importlib.util
    from pathlib import Path
    from starlette.testclient import TestClient
    import secrets

    spec = importlib.util.spec_from_file_location("verificar", Path(__file__).resolve().parents[1] / "verificar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    monkeypatch.chdir(tmp_path)
    key = secrets.token_urlsafe()
    s.KEY.write_text(key)
    with TestClient(s.app_con_clave(key)) as client:
        class Conexion:
            def __init__(self, host, port, timeout):
                assert host == "127.0.0.1" and port == 8765

            def request(self, method, path, body, headers):
                self.response = client.request(method, path, content=body, headers=headers)

            def getresponse(self):
                self.response.status = self.response.status_code
                return self.response

            def close(self):
                pass

        monkeypatch.setattr(modulo, "HTTPConnection", Conexion)
        modulo.verificar(8765)
