"""Dos agentes diferenciados + chatbot. Usan funciones de negocio sobre la BD; el LLM (opcional) solo redacta."""
import json, os, math, unicodedata, datetime as dt, urllib.request
import services as S
from db import conn

AVISO = "Respuesta generada por el sistema (IA/lógica sobre datos reales). Las recomendaciones requieren validación humana."
def fmt(x): return "$" + f"{x:,.0f}".replace(",", ".")
def norm(t): return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")

def llm(prompt):
    """Redacción opcional con un LLM (Anthropic). Sin ANTHROPIC_API_KEY devuelve None y el sistema usa plantillas."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key: return None
    try:
        body = {"model": os.environ.get("LLM_MODEL", "claude-sonnet-4-6"), "max_tokens": 500,
                "system": "Eres analista de un supermercado. Responde en español, breve, usando SOLO los datos proporcionados. Si faltan datos, dilo.",
                "messages": [{"role": "user", "content": prompt}]}
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
              {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=20))["content"][0]["text"]
    except Exception: return None

# ---------- Agente 1: analista de inventario ----------
def agente_inventario(dias=30):
    desde = (dt.date.today() - dt.timedelta(days=dias)).isoformat()
    c = conn()
    try:
        vd = {r[0]: r[1] / dias for r in c.execute("SELECT i.producto_id,SUM(i.cantidad) FROM venta_items i JOIN ventas v ON v.id=i.venta_id WHERE date(v.fecha)>=? GROUP BY 1", (desde,))}
        pend = {r[0]: r[1] for r in c.execute("SELECT producto_id,SUM(cantidad) FROM pedidos WHERE estado='PENDIENTE' GROUP BY 1")}
        prods = [dict(r) for r in c.execute("SELECT p.*,pr.nombre proveedor FROM productos p LEFT JOIN proveedores pr ON pr.id=p.proveedor_id WHERE activo=1 AND stock<=stock_min")]
    finally: c.close()
    rec = []
    for p in prods:
        v = vd.get(p["id"], 0); cob = round(p["stock"] / v, 1) if v > 0 else None
        prio = "CRÍTICA" if p["stock"] == 0 else "ALTA" if cob is not None and cob <= 3 else "MEDIA"
        sug = max(p["stock_min"] * 2 - p["stock"], math.ceil(v * 14) - p["stock"], 0); camino = pend.get(p["id"], 0)
        rec.append({"producto_id": p["id"], "producto": p["nombre"], "stock": p["stock"], "stock_min": p["stock_min"], "venta_diaria": round(v, 2),
                    "cobertura_dias": cob, "prioridad": prio, "pedido_en_camino": camino, "cantidad_sugerida": max(sug - camino, 0), "proveedor": p["proveedor"],
                    "motivo": f"Stock {p['stock']} ≤ mínimo {p['stock_min']}; " + (f"cobertura ≈ {cob} días." if cob is not None else "sin ventas recientes.")})
    rec.sort(key=lambda r: ({"CRÍTICA": 0, "ALTA": 1, "MEDIA": 2}[r["prioridad"]], r["cobertura_dias"] if r["cobertura_dias"] is not None else 999))
    out = {"agente": "Analista de inventario", "recomendaciones": rec, "requiere_validacion_humana": True, "aviso": AVISO,
           "criterios": ["Se evalúan productos activos con stock ≤ stock mínimo.", f"Venta diaria = unidades vendidas en {dias} días / {dias}.",
                         "Prioridad: CRÍTICA (stock 0), ALTA (cobertura ≤ 3 días), MEDIA (resto).", "Sugerido = max(2×mínimo − stock, 14 días de venta − stock) − pedidos en camino."]}
    txt = llm("Resume en 3 líneas las prioridades de reposición:\n" + json.dumps(rec[:8], ensure_ascii=False))
    out["resumen"] = txt or f"{len(rec)} productos bajo el mínimo; {sum(r['prioridad'] == 'CRÍTICA' for r in rec)} agotados."
    out["resumen_generado_por"] = "LLM" if txt else "reglas"
    with conn() as c2: S.audit(c2, "agente_inventario", "EJECUTAR", f"{len(rec)} recomendaciones")
    return out

# ---------- Agente 2: analista comercial (consume al agente 1) ----------
def agente_comercial():
    k = S.kpis(); g = k["graficos"]; h = dt.date.today()
    def tot(a, b): return S.q("SELECT COALESCE(SUM(total),0) t FROM ventas WHERE date(fecha) BETWEEN ? AND ?", (a.isoformat(), b.isoformat()))[0]["t"]
    rec, prev = tot(h - dt.timedelta(14), h), tot(h - dt.timedelta(29), h - dt.timedelta(15))
    var = (rec - prev) / prev * 100 if prev else 0
    inv = agente_inventario(); alerta = {r["producto"] for r in inv["recomendaciones"]}
    acciones = []
    for t in g["top_productos"][:5]:
        acciones.append(f"«{t['producto']}» es top en ventas pero tiene stock bajo: priorizar reposición antes de promocionarlo." if t["producto"] in alerta
                        else f"Mantener visibilidad de «{t['producto']}» (top: {t['unidades']} uds, {fmt(t['ingresos'])}).")
    suc = sorted(g["ventas_sucursal"], key=lambda x: x["total"])
    if suc: acciones.append(f"Reforzar acciones comerciales en {suc[0]['sucursal']} (menor venta: {fmt(suc[0]['total'])}).")
    for b in S.baja_rotacion(k["periodo"].split(" a ")[0], k["periodo"].split(" a ")[1])[:4]:
        if b["stock"] > b["stock_min"]: acciones.append(f"Promoción/combo para «{b['nombre']}»: {b['unidades']} uds vendidas con {b['stock']} en stock.")
    out = {"agente": "Analista comercial", "tendencia": {"ultimos_15_dias": rec, "15_dias_previos": prev, "variacion_pct": round(var, 1)},
           "ventas_por_sucursal": g["ventas_sucursal"], "acciones_sugeridas": acciones, "requiere_validacion_humana": True, "aviso": AVISO,
           "interaccion": {"consume_de": "Analista de inventario", "productos_en_alerta": sorted(alerta)},
           "contraste_dashboard": {x["nombre"]: x["valor"] for x in k["kpis"] if x["nombre"] in ("Ventas totales", "Ticket promedio", "Margen bruto")}}
    txt = llm("Redacta 3 recomendaciones comerciales a partir de:\n" + json.dumps({"tendencia": out["tendencia"], "acciones": acciones}, ensure_ascii=False))
    out["resumen"] = txt or f"Ventas de los últimos 15 días: {fmt(rec)} ({var:+.1f}% frente a los 15 días previos)."
    out["resumen_generado_por"] = "LLM" if txt else "reglas"
    with conn() as c2: S.audit(c2, "agente_comercial", "EJECUTAR", f"variacion={var:.1f}%")
    return out

# ---------- Chatbot ----------
def chat(pregunta):
    t = norm(pregunta or "").strip()
    if not t: raise ValueError("Escribe una pregunta.")
    has = lambda *w: any(x in t for x in w)
    k = S.kpis(); K = {x["nombre"]: x for x in k["kpis"]}; g = k["graficos"]; per = k["periodo"]
    fuente = "Funciones de negocio sobre la BD"
    if has("agot", "riesgo", "reponer", "reposicion", "stock"):
        r = agente_inventario()["recomendaciones"]
        resp = "Productos en riesgo: " + "; ".join(f"{x['producto']} (stock {x['stock']}, {x['prioridad']})" for x in r[:8]) if r else "No hay productos por debajo del stock mínimo."
        fuente = "Agente de inventario"
    elif has("mas vend", "mayor volumen", "top", "mas ventas") and has("producto", "articulo", "vend"):
        resp = "Top por ingresos: " + "; ".join(f"{x['producto']} ({x['unidades']} uds, {fmt(x['ingresos'])})" for x in g["top_productos"][:5]) + f". Periodo {per}."
    elif has("sucursal"):
        s = g["ventas_sucursal"]
        if not s: resp = "No hay ventas por sucursal en el periodo."
        elif has("menor", "menos", "peor", "baja"): resp = f"La sucursal con menores ventas es {s[-1]['sucursal']} ({fmt(s[-1]['total'])}) en {per}."
        else: resp = "Ventas por sucursal: " + "; ".join(f"{x['sucursal']} {fmt(x['total'])}" for x in s) + f" ({per})."
    elif has("proveedor", "pedido"):
        p = S.listar_pedidos("PENDIENTE")
        resp = "Pedidos pendientes: " + "; ".join(f"#{x['id']} {x['proveedor']} → {x['producto']} ×{x['cantidad']} (esperado {x['fecha_esperada']})" for x in p) if p else "No hay pedidos pendientes."
    elif has("recomend", "accion", "estrategia", "comercial", "tendencia"):
        a = agente_comercial(); resp = a["resumen"] + " Acciones: " + " | ".join(a["acciones_sugeridas"][:4]); fuente = "Agente comercial"
    elif has("baja rotacion", "rotacion"):
        b = S.baja_rotacion(*per.split(" a ")); resp = f"{len(b)} productos de baja rotación: " + "; ".join(f"{x['nombre']} ({x['unidades']} uds)" for x in b[:8]) if b else "No hay productos de baja rotación."
    elif has("ticket"): resp = f"Ticket promedio: {fmt(K['Ticket promedio']['valor'])} ({per})."
    elif has("margen"): resp = f"Margen bruto: {K['Margen bruto']['valor']:.1f}% ({per})."
    elif has("recurrente", "frecuente", "fiel"): resp = f"Clientes recurrentes: {int(K['Clientes recurrentes']['valor'])} ({per})."
    elif has("venta", "vendimos", "facturacion", "ingreso"): resp = f"Ventas totales: {fmt(K['Ventas totales']['valor'])} ({per})."
    elif has("hola", "ayuda", "que puedes"):
        resp = "Puedo responder sobre: productos más vendidos, riesgo de agotamiento, ventas por sucursal, pedidos pendientes, ticket promedio, margen, clientes recurrentes, baja rotación y recomendaciones comerciales."
    else:
        return {"respuesta": "No tengo información suficiente en el sistema para responder eso. Prueba con ventas, inventario, sucursales o pedidos.", "fuente": "ninguna", "aviso": AVISO}
    mejor = llm(f"Pregunta: {pregunta}\nDatos del sistema: {resp}\nResponde de forma natural usando solo estos datos.")
    return {"respuesta": mejor or resp, "fuente": fuente, "redactado_por": "LLM" if mejor else "plantilla", "aviso": AVISO}
