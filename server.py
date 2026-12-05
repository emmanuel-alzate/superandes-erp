"""Servidor HTTP (librería estándar). Ejecutar: python server.py  → http://localhost:8000"""
import json, os, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import db, services as S, agents as A

STATIC = os.path.join(os.path.dirname(__file__), "static", "index.html")

def dispatch(m, p, q, b):
    mt = re.fullmatch(r"/api/(productos|pedidos)/(\d+)(/recibir)?", p); pid = int(mt.group(2)) if mt else None
    if m == "GET":
        if p == "/api/productos": return S.listar_productos(q.get("q"))
        if p == "/api/sucursales": return S.q("SELECT * FROM sucursales")
        if p == "/api/proveedores": return S.q("SELECT * FROM proveedores")
        if p == "/api/clientes": return S.q("SELECT * FROM clientes")
        if p == "/api/ventas": return S.listar_ventas()
        if p == "/api/pedidos": return S.listar_pedidos(q.get("estado"))
        if p == "/api/kpis": return S.kpis(q.get("desde"), q.get("hasta"), q.get("sucursal"))
        if p == "/api/agentes/inventario": return A.agente_inventario()
        if p == "/api/agentes/comercial": return A.agente_comercial()
        if p == "/api/auditoria": return S.q("SELECT * FROM auditoria ORDER BY id DESC LIMIT 60")
        if p == "/api/reporte.csv": return S.q("SELECT p.nombre,p.categoria,p.precio,p.costo,p.stock,p.stock_min FROM productos p WHERE activo=1")
    if m == "POST":
        if p == "/api/productos": return S.crear_producto(b)
        if p == "/api/ventas": return S.crear_venta(int(b.get("sucursal_id") or 0), int(b["cliente_id"]) if b.get("cliente_id") else None, b.get("items"))
        if p == "/api/pedidos": return S.crear_pedido(b)
        if mt and mt.group(3): return S.recibir_pedido(pid)
        if p == "/api/chat": return A.chat(b.get("pregunta"))
    if m == "PUT" and mt and mt.group(1) == "productos": return S.actualizar_producto(pid, b)
    if m == "DELETE" and mt and mt.group(1) == "productos": return S.eliminar_producto(pid)
    raise LookupError("Ruta no encontrada")

class H(BaseHTTPRequestHandler):
    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def _go(self, m):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if m == "GET" and u.path in ("/", "/index.html"):
                return self._send(200, open(STATIC, "rb").read(), "text/html; charset=utf-8")
            n = int(self.headers.get("Content-Length") or 0); b = {}
            if m in ("POST", "PUT") and n:
                try: b = json.loads(self.rfile.read(n))
                except json.JSONDecodeError: raise ValueError("El cuerpo no es un JSON válido.")
            if not isinstance(b, dict): raise ValueError("El cuerpo debe ser un objeto JSON.")
            self._send(200, dispatch(m, u.path, q, b))
        except ValueError as e: self._send(400, {"error": str(e)})
        except LookupError as e: self._send(404, {"error": str(e)})
        except Exception as e: print("ERROR:", repr(e)); self._send(500, {"error": "Error interno del servidor."})
    do_GET = lambda s: s._go("GET"); do_POST = lambda s: s._go("POST"); do_PUT = lambda s: s._go("PUT"); do_DELETE = lambda s: s._go("DELETE")
    def log_message(self, *a): pass

if __name__ == "__main__":
    db.init(); port = int(os.environ.get("PORT", 8000))
    print(f"SuperAndes ERP en http://localhost:{port}"); ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
