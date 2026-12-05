"""Base de datos SQLite: esquema y datos de demostración ficticios."""
import sqlite3, random, os, datetime as dt
DB = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "supermercado.db"))

def conn():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); return c

SCHEMA = """
CREATE TABLE IF NOT EXISTS sucursales(id INTEGER PRIMARY KEY, nombre TEXT UNIQUE NOT NULL, ciudad TEXT);
CREATE TABLE IF NOT EXISTS proveedores(id INTEGER PRIMARY KEY, nombre TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS productos(id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, categoria TEXT DEFAULT 'General',
  precio REAL NOT NULL CHECK(precio>0), costo REAL NOT NULL CHECK(costo>=0), stock INTEGER NOT NULL DEFAULT 0 CHECK(stock>=0),
  stock_min INTEGER NOT NULL DEFAULT 10 CHECK(stock_min>=0), activo INTEGER NOT NULL DEFAULT 1, proveedor_id INTEGER REFERENCES proveedores(id));
CREATE TABLE IF NOT EXISTS clientes(id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, email TEXT);
CREATE TABLE IF NOT EXISTS ventas(id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, sucursal_id INTEGER NOT NULL REFERENCES sucursales(id),
  cliente_id INTEGER REFERENCES clientes(id), total REAL NOT NULL);
CREATE TABLE IF NOT EXISTS venta_items(id INTEGER PRIMARY KEY, venta_id INTEGER NOT NULL REFERENCES ventas(id),
  producto_id INTEGER NOT NULL REFERENCES productos(id), cantidad INTEGER NOT NULL CHECK(cantidad>0), precio REAL NOT NULL, costo REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pedidos(id INTEGER PRIMARY KEY, proveedor_id INTEGER NOT NULL REFERENCES proveedores(id),
  producto_id INTEGER NOT NULL REFERENCES productos(id), cantidad INTEGER NOT NULL CHECK(cantidad>0), fecha TEXT NOT NULL,
  fecha_esperada TEXT NOT NULL, fecha_entrega TEXT, estado TEXT NOT NULL DEFAULT 'PENDIENTE' CHECK(estado IN('PENDIENTE','ENTREGADO','CANCELADO')));
CREATE TABLE IF NOT EXISTS auditoria(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT, accion TEXT, detalle TEXT);
"""
PRODUCTOS = [("Arroz 1kg","Despensa",4200),("Aceite 1L","Despensa",12500),("Leche 1L","Lácteos",4300),("Huevos x30","Lácteos",17500),
 ("Pan tajado","Panadería",6800),("Café 500g","Despensa",18900),("Azúcar 1kg","Despensa",4600),("Pollo 1kg","Carnes",11900),
 ("Carne molida 500g","Carnes",14800),("Papa 1kg","Frutas y verduras",3200),("Tomate 1kg","Frutas y verduras",3900),("Cebolla 1kg","Frutas y verduras",3400),
 ("Banano 1kg","Frutas y verduras",2800),("Gaseosa 2L","Bebidas",7900),("Agua 600ml","Bebidas",2200),("Jugo 1L","Bebidas",5600),
 ("Detergente 1kg","Aseo",15800),("Jabón de baño x3","Aseo",8900),("Papel higiénico x12","Aseo",21900),("Crema dental","Aseo",9800),
 ("Pasta 500g","Despensa",3600),("Atún lata","Despensa",5400),("Salsa de soya","Despensa",9300),("Mermelada 300g","Despensa",8100)]

def init(seed=True):
    c = conn(); c.executescript(SCHEMA)
    if seed and not c.execute("SELECT 1 FROM productos").fetchone(): _seed(c)
    c.commit(); c.close()

def _seed(c):
    r = random.Random(42); hoy = dt.date.today()
    for i, (n, ci) in enumerate([("Sucursal Norte","Medellín"),("Sucursal Centro","Medellín"),("Sucursal Sur","Envigado")], 1):
        c.execute("INSERT INTO sucursales VALUES(?,?,?)", (i, n, ci))
    for i, n in enumerate(["Distribuidora Andina","Lácteos del Valle","Aseo Total S.A.","Frutas y Verduras Agro"], 1):
        c.execute("INSERT INTO proveedores VALUES(?,?)", (i, n))
    over = {0: 0, 3: 4, 7: 6, 13: 0, 5: 9}  # agotados / bajos a propósito
    for i, (n, cat, pr) in enumerate(PRODUCTOS, 1):
        prov = {"Despensa":1,"Lácteos":2,"Panadería":2,"Aseo":3}.get(cat, 4) if cat != "Carnes" else 4
        c.execute("INSERT INTO productos(id,nombre,categoria,precio,costo,stock,stock_min,proveedor_id) VALUES(?,?,?,?,?,?,?,?)",
                  (i, n, cat, pr, round(pr*r.uniform(.68,.82)), over.get(i-1, r.randint(25, 160)), 15, prov))
    for i in range(1, 31):
        c.execute("INSERT INTO clientes VALUES(?,?,?)", (i, f"Cliente Ficticio {i:02d}", f"cliente{i}@example.com"))
    pesos = [5]*12 + [2]*8 + [1]*2 + [0.0]*2   # los 2 últimos nunca se venden (baja rotación)
    prods = {p["id"]: p for p in c.execute("SELECT * FROM productos")}
    for v in range(1, 451):
        f = hoy - dt.timedelta(days=r.randint(0, 59))
        suc = r.choices([1,2,3], [4,4,2])[0]
        cli = r.randint(1, 30) if r.random() < .8 else None
        items = {}
        for _ in range(r.randint(1, 5)):
            pid = r.choices(range(1, 25), pesos)[0]; items[pid] = items.get(pid, 0) + r.randint(1, 4)
        total = sum(prods[p]["precio"]*q for p, q in items.items())
        c.execute("INSERT INTO ventas VALUES(?,?,?,?,?)", (v, f"{f.isoformat()}T{r.randint(8,21):02d}:{r.randint(0,59):02d}:00", suc, cli, total))
        for p, q in items.items():
            c.execute("INSERT INTO venta_items(venta_id,producto_id,cantidad,precio,costo) VALUES(?,?,?,?,?)", (v, p, q, prods[p]["precio"], prods[p]["costo"]))
    for i in range(14):
        pid = r.randint(1, 24); f = hoy - dt.timedelta(days=r.randint(1, 40)); esp = f + dt.timedelta(days=r.randint(2, 5))
        if i < 8:
            ent = esp + dt.timedelta(days=r.choice([-1, 0, 0, 2])); est = "ENTREGADO"
        else:
            ent = None; est = "PENDIENTE"; esp = hoy + dt.timedelta(days=r.randint(-3, 6))
        c.execute("INSERT INTO pedidos(proveedor_id,producto_id,cantidad,fecha,fecha_esperada,fecha_entrega,estado) VALUES(?,?,?,?,?,?,?)",
                  (prods[pid]["proveedor_id"], pid, r.randint(30, 120), f.isoformat(), esp.isoformat(), ent.isoformat() if ent else None, est))

if __name__ == "__main__":
    init(); print("Base de datos lista en", DB)
