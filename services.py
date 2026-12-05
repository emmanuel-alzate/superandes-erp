"""Lógica de negocio: CRUD, ventas, pedidos y KPI (todo calculado desde la BD)."""
import datetime as dt, sqlite3
from db import conn
UMBRAL_ROTACION = 5  # unidades mínimas vendidas en el periodo para no ser "baja rotación"

def hoy(): return dt.date.today().isoformat()
def q(sql, a=()):
    c = conn()
    try: return [dict(r) for r in c.execute(sql, a)]
    finally: c.close()
def audit(c, actor, accion, detalle):
    c.execute("INSERT INTO auditoria(ts,actor,accion,detalle) VALUES(?,?,?,?)", (dt.datetime.now().isoformat(timespec="seconds"), actor, accion, detalle))

# ---------- Productos (CRUD) ----------
def _validar(d):
    nombre = str(d.get("nombre", "")).strip()
    if len(nombre) < 2: raise ValueError("El nombre es obligatorio (mínimo 2 caracteres).")
    try:
        precio, costo = float(d["precio"]), float(d["costo"])
        stock, smin = int(d.get("stock", 0)), int(d.get("stock_min", 10))
    except (KeyError, TypeError, ValueError): raise ValueError("Precio, costo, stock y stock mínimo deben ser numéricos.")
    if precio <= 0 or costo < 0 or stock < 0 or smin < 0: raise ValueError("Valores inválidos: precio > 0 y demás campos ≥ 0.")
    if costo > precio: raise ValueError("El costo no puede ser mayor que el precio de venta.")
    return (nombre, (str(d.get("categoria") or "General")).strip(), precio, costo, stock, smin, d.get("proveedor_id") or None)

def listar_productos(texto=None):
    sql = "SELECT p.*, pr.nombre proveedor FROM productos p LEFT JOIN proveedores pr ON pr.id=p.proveedor_id WHERE p.activo=1"
    a = ()
    if texto: sql += " AND (p.nombre LIKE ? OR p.categoria LIKE ?)"; a = (f"%{texto}%",) * 2
    return q(sql + " ORDER BY p.nombre", a)

def crear_producto(d, actor="usuario"):
    v = _validar(d)
    try:
        with conn() as c:
            cur = c.execute("INSERT INTO productos(nombre,categoria,precio,costo,stock,stock_min,proveedor_id) VALUES(?,?,?,?,?,?,?)", v)
            audit(c, actor, "CREAR_PRODUCTO", f"id={cur.lastrowid} {v[0]}")
    except sqlite3.IntegrityError: raise ValueError("Proveedor inexistente o datos inconsistentes.")
    return {"id": cur.lastrowid}

def actualizar_producto(pid, d, actor="usuario"):
    v = _validar(d)
    with conn() as c:
        n = c.execute("UPDATE productos SET nombre=?,categoria=?,precio=?,costo=?,stock=?,stock_min=?,proveedor_id=? WHERE id=? AND activo=1", v + (pid,)).rowcount
        if not n: raise ValueError("Producto no encontrado.")
        audit(c, actor, "ACTUALIZAR_PRODUCTO", f"id={pid}")
    return {"ok": True}

def eliminar_producto(pid, actor="usuario"):
    with conn() as c:
        if not c.execute("SELECT 1 FROM productos WHERE id=? AND activo=1", (pid,)).fetchone(): raise ValueError("Producto no encontrado.")
        if c.execute("SELECT 1 FROM venta_items WHERE producto_id=?", (pid,)).fetchone() or c.execute("SELECT 1 FROM pedidos WHERE producto_id=?", (pid,)).fetchone():
            c.execute("UPDATE productos SET activo=0 WHERE id=?", (pid,)); msg = "Producto con historial: se desactivó (no se borra para preservar la integridad)."
        else:
            c.execute("DELETE FROM productos WHERE id=?", (pid,)); msg = "Producto eliminado."
        audit(c, actor, "ELIMINAR_PRODUCTO", f"id={pid} {msg}")
    return {"mensaje": msg}

# ---------- Flujo de negocio: venta (descuenta inventario) ----------
def crear_venta(sucursal_id, cliente_id, items, actor="usuario"):
    if not isinstance(items, list) or not items: raise ValueError("La venta debe tener al menos un producto.")
    try:
        with conn() as c:
            if not c.execute("SELECT 1 FROM sucursales WHERE id=?", (sucursal_id,)).fetchone(): raise ValueError("Sucursal inexistente.")
            if cliente_id and not c.execute("SELECT 1 FROM clientes WHERE id=?", (cliente_id,)).fetchone(): raise ValueError("Cliente inexistente.")
            lineas, total = [], 0
            for it in items:
                try: pid, qty = int(it["producto_id"]), int(it["cantidad"])
                except (KeyError, TypeError, ValueError): raise ValueError("Ítem inválido en la venta.")
                if qty <= 0: raise ValueError("La cantidad debe ser mayor que cero.")
                p = c.execute("SELECT * FROM productos WHERE id=? AND activo=1", (pid,)).fetchone()
                if not p: raise ValueError(f"Producto {pid} inexistente o inactivo.")
                if p["stock"] < qty: raise ValueError(f"Stock insuficiente de «{p['nombre']}» (disponible: {p['stock']}).")
                lineas.append((p, qty)); total += p["precio"] * qty
            cur = c.execute("INSERT INTO ventas(fecha,sucursal_id,cliente_id,total) VALUES(?,?,?,?)", (dt.datetime.now().isoformat(timespec="seconds"), sucursal_id, cliente_id, total))
            for p, qty in lineas:
                c.execute("INSERT INTO venta_items(venta_id,producto_id,cantidad,precio,costo) VALUES(?,?,?,?,?)", (cur.lastrowid, p["id"], qty, p["precio"], p["costo"]))
                c.execute("UPDATE productos SET stock=stock-? WHERE id=?", (qty, p["id"]))
            audit(c, actor, "CREAR_VENTA", f"venta={cur.lastrowid} total={total:.0f} sucursal={sucursal_id}")
    except sqlite3.IntegrityError: raise ValueError("No se pudo registrar la venta: stock insuficiente o datos inconsistentes.")
    return {"id": cur.lastrowid, "total": total}

def listar_ventas(limit=25):
    return q("SELECT v.id,v.fecha,s.nombre sucursal,c.nombre cliente,v.total FROM ventas v JOIN sucursales s ON s.id=v.sucursal_id LEFT JOIN clientes c ON c.id=v.cliente_id ORDER BY v.id DESC LIMIT ?", (limit,))

# ---------- Pedidos a proveedores ----------
def crear_pedido(d, actor="usuario"):
    try: prov, prod, cant, dias = int(d["proveedor_id"]), int(d["producto_id"]), int(d["cantidad"]), int(d.get("dias_entrega", 3))
    except (KeyError, TypeError, ValueError): raise ValueError("Datos de pedido inválidos.")
    if cant <= 0 or dias < 0: raise ValueError("Cantidad > 0 y días de entrega ≥ 0.")
    h = dt.date.today()
    try:
        with conn() as c:
            cur = c.execute("INSERT INTO pedidos(proveedor_id,producto_id,cantidad,fecha,fecha_esperada) VALUES(?,?,?,?,?)", (prov, prod, cant, h.isoformat(), (h + dt.timedelta(days=dias)).isoformat()))
            audit(c, actor, "CREAR_PEDIDO", f"pedido={cur.lastrowid} producto={prod} cant={cant}")
    except sqlite3.IntegrityError: raise ValueError("Proveedor o producto inexistente.")
    return {"id": cur.lastrowid}

def recibir_pedido(pid, actor="usuario"):
    with conn() as c:
        p = c.execute("SELECT * FROM pedidos WHERE id=?", (pid,)).fetchone()
        if not p: raise ValueError("Pedido no encontrado.")
        if p["estado"] != "PENDIENTE": raise ValueError(f"El pedido ya está {p['estado']}.")
        c.execute("UPDATE pedidos SET estado='ENTREGADO', fecha_entrega=? WHERE id=?", (hoy(), pid))
        c.execute("UPDATE productos SET stock=stock+? WHERE id=?", (p["cantidad"], p["producto_id"]))
        audit(c, actor, "RECIBIR_PEDIDO", f"pedido={pid} +{p['cantidad']} uds al producto {p['producto_id']}")
    return {"ok": True}

def listar_pedidos(estado=None):
    sql = "SELECT d.*, pr.nombre proveedor, p.nombre producto FROM pedidos d JOIN proveedores pr ON pr.id=d.proveedor_id JOIN productos p ON p.id=d.producto_id"
    a = ()
    if estado: sql += " WHERE d.estado=?"; a = (estado,)
    return q(sql + " ORDER BY d.id DESC", a)

# ---------- KPI ----------
def baja_rotacion(desde, hasta, sucursal=None):
    suc = " AND v.sucursal_id=:s" if sucursal else ""
    return q(f"""SELECT p.id,p.nombre,p.stock,p.stock_min,COALESCE((SELECT SUM(i.cantidad) FROM venta_items i JOIN ventas v ON v.id=i.venta_id
      WHERE i.producto_id=p.id AND date(v.fecha) BETWEEN :d AND :h{suc}),0) unidades FROM productos p WHERE p.activo=1
      AND unidades < :u ORDER BY unidades""", {"d": desde, "h": hasta, "s": sucursal, "u": UMBRAL_ROTACION})

def kpis(desde=None, hasta=None, sucursal=None):
    hasta = hasta or hoy(); desde = desde or (dt.date.today() - dt.timedelta(days=30)).isoformat()
    try: dt.date.fromisoformat(desde); dt.date.fromisoformat(hasta)
    except ValueError: raise ValueError("Fechas inválidas (use AAAA-MM-DD).")
    if desde > hasta: raise ValueError("La fecha inicial no puede ser posterior a la final.")
    sucursal = int(sucursal) if sucursal else None
    suc = " AND v.sucursal_id=:s" if sucursal else ""; P = {"d": desde, "h": hasta, "s": sucursal}
    base = f"FROM ventas v WHERE date(v.fecha) BETWEEN :d AND :h{suc}"
    tot, n = [list(x.values()) for x in q(f"SELECT COALESCE(SUM(total),0) t, COUNT(*) n {base}", P)][0]
    cogs = q(f"SELECT COALESCE(SUM(i.cantidad*i.costo),0) x FROM venta_items i JOIN ventas v ON v.id=i.venta_id WHERE date(v.fecha) BETWEEN :d AND :h{suc}", P)[0]["x"]
    act, agot = [list(x.values()) for x in q("SELECT COUNT(*) a, SUM(stock=0) b FROM productos WHERE activo=1")][0]; agot = agot or 0
    inv = q("SELECT COALESCE(SUM(stock*costo),0) x FROM productos WHERE activo=1")[0]["x"]
    rec = q(f"SELECT COUNT(*) n FROM (SELECT cliente_id FROM ventas v WHERE cliente_id IS NOT NULL AND date(v.fecha) BETWEEN :d AND :h{suc} GROUP BY cliente_id HAVING COUNT(*)>1)", P)[0]["n"]
    ped = q("SELECT COUNT(*) debe, COALESCE(SUM(estado='ENTREGADO' AND fecha_entrega<=fecha_esperada),0) ok FROM pedidos WHERE estado IN('ENTREGADO','PENDIENTE') AND fecha_esperada<=:h AND fecha_esperada>=:d", P)[0]
    periodo = f"{desde} a {hasta}"
    def k(nombre, valor, unidad, defin, formula, fuente): return {"nombre": nombre, "valor": round(valor, 2), "unidad": unidad, "definicion": defin, "formula": formula, "periodo": periodo, "fuente": fuente}
    lista = [
        k("Ventas totales", tot, "COP", "Valor de las ventas del periodo.", "Σ ventas.total", "tabla ventas"),
        k("Ticket promedio", tot / n if n else 0, "COP", "Valor medio por venta.", "ventas totales / nº de ventas", "tabla ventas"),
        k("Margen bruto", (tot - cogs) / tot * 100 if tot else 0, "%", "Rentabilidad sobre ventas.", "(ventas − costo vendido) / ventas × 100", "ventas, venta_items"),
        k("Nivel de agotamiento", agot / act * 100 if act else 0, "%", "Productos activos sin existencias (foto actual).", "agotados / activos × 100", "tabla productos"),
        k("Productos de baja rotación", len(baja_rotacion(desde, hasta, sucursal)), "productos", f"Activos con menos de {UMBRAL_ROTACION} unidades vendidas en el periodo.", f"count(unidades < {UMBRAL_ROTACION})", "productos, venta_items"),
        k("Cumplimiento de pedidos", ped["ok"] / ped["debe"] * 100 if ped["debe"] else 0, "%", "Pedidos entregados a tiempo sobre los que debían entregarse (todas las sucursales).", "entregados a tiempo / debían entregarse × 100", "tabla pedidos"),
        k("Clientes recurrentes", rec, "clientes", "Clientes con más de una compra en el periodo.", "count(clientes con >1 venta)", "tabla ventas"),
        k("Rotación de inventario", cogs / inv if inv else 0, "veces", "Costo vendido / inventario valorizado actual (aproximación al inventario promedio).", "costo vendido / Σ(stock × costo)", "venta_items, productos"),
    ]
    graf = {
        "ventas_dia": q(f"SELECT date(v.fecha) dia, SUM(total) total {base} GROUP BY dia ORDER BY dia", P),
        "ventas_sucursal": q("SELECT s.nombre sucursal, COALESCE(SUM(v.total),0) total FROM sucursales s LEFT JOIN ventas v ON v.sucursal_id=s.id AND date(v.fecha) BETWEEN :d AND :h GROUP BY s.id ORDER BY total DESC", P),
        "top_productos": q(f"SELECT p.nombre producto, SUM(i.cantidad) unidades, SUM(i.cantidad*i.precio) ingresos FROM venta_items i JOIN ventas v ON v.id=i.venta_id JOIN productos p ON p.id=i.producto_id WHERE date(v.fecha) BETWEEN :d AND :h{suc} GROUP BY p.id ORDER BY ingresos DESC LIMIT 8", P),
    }
    return {"kpis": lista, "graficos": graf, "periodo": periodo}
