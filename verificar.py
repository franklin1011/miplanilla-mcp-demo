"""Valida una demo local ya iniciada sin enviar datos a servicios externos."""

import argparse
import json
from http.client import HTTPConnection, HTTPException
from pathlib import Path


def verificar(port):
    key = Path(".env.mcp").read_text().strip()
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    def post(payload, expected=200):
        conn = HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            conn.request("POST", "/mcp", json.dumps(payload), headers)
            response = conn.getresponse()
            if response.status != expected:
                raise SystemExit(f"Respuesta HTTP {response.status}. Se esperaba {expected}.")
            return json.loads(response.read()) if expected == 200 else None
        finally:
            conn.close()

    def rpc(i, method, **params):
        data = post({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        if "result" not in data:
            raise SystemExit(f"Falló {method}. Revisa la versión y el modo del servidor.")
        return data["result"]

    post({}, 403)
    headers["X-MCP-Key"] = key
    info = rpc(1, "initialize", protocolVersion="2025-11-25", capabilities={},
               clientInfo={"name": "demo-local", "version": "1"})
    headers["MCP-Protocol-Version"] = info["protocolVersion"]
    post({"jsonrpc": "2.0", "method": "notifications/initialized"}, 202)
    tools = {t["name"] for t in rpc(2, "tools/list")["tools"]}
    if tools != {"consultar_adres", "consultar_ruaf"}:
        raise SystemExit("Listado de herramientas inesperado.")
    for i, name in enumerate(sorted(tools), 3):
        args = {"numero_documento": "00000000", "autorizacion_cliente": False}
        if name == "consultar_ruaf":
            args["fecha_expedicion"] = "01/01/2000"
        result = rpc(i, "tools/call", name=name, arguments=args)
        if result.get("isError") or "Simulación" not in str(result):
            raise SystemExit(f"{name} sin simulación. Confirma que iniciaste en modo DEMO.")
        print(f"OK {name}")
    print("OK autenticación y protocolo MCP local. Falta comprobar el túnel y GoHighLevel.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    try:
        verificar(parser.parse_args().port)
    except (OSError, HTTPException, ValueError, KeyError):
        raise SystemExit("Revisa la carpeta, la clave local, el servidor y el puerto.") from None
