import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import db
db.DB = os.path.join(tempfile.mkdtemp(), "test.db")
import services as S, agents as A

class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls): db.init()
    def test_crud_validaciones(self):
        with self.assertRaises(ValueError): S.crear_producto({"nombre": "X", "precio": 10, "costo": 5})
        with self.assertRaises(ValueError): S.crear_producto({"nombre": "Prueba", "precio": -1, "costo": 5})
        with self.assertRaises(ValueError): S.crear_producto({"nombre": "Prueba", "precio": 5, "costo": 9})
        pid = S.crear_producto({"nombre": "Producto test", "precio": 1000, "costo": 600, "stock": 10})["id"]
        S.actualizar_producto(pid, {"nombre": "Producto test 2", "precio": 1200, "costo": 600, "stock": 10})
        self.assertEqual(S.eliminar_producto(pid)["mensaje"], "Producto eliminado.")
    def test_venta_descuenta_stock_y_valida(self):
        pid = S.crear_producto({"nombre": "Venta test", "precio": 1000, "costo": 600, "stock": 5})["id"]
        S.crear_venta(1, None, [{"producto_id": pid, "cantidad": 3}])
        self.assertEqual(S.q("SELECT stock FROM productos WHERE id=?", (pid,))[0]["stock"], 2)
        with self.assertRaises(ValueError): S.crear_venta(1, None, [{"producto_id": pid, "cantidad": 3}])
        with self.assertRaises(ValueError): S.crear_venta(1, None, [])
        with self.assertRaises(ValueError): S.crear_venta(99, None, [{"producto_id": pid, "cantidad": 1}])
    def test_recibir_pedido(self):
        pid = S.crear_producto({"nombre": "Pedido test", "precio": 1000, "costo": 600, "stock": 1})["id"]
        oid = S.crear_pedido({"proveedor_id": 1, "producto_id": pid, "cantidad": 20})["id"]
        S.recibir_pedido(oid)
        self.assertEqual(S.q("SELECT stock FROM productos WHERE id=?", (pid,))[0]["stock"], 21)
        with self.assertRaises(ValueError): S.recibir_pedido(oid)
    def test_kpi_ventas_coincide_con_sql(self):
        k = S.kpis("2000-01-01", S.hoy()); v = {x["nombre"]: x["valor"] for x in k["kpis"]}
        self.assertAlmostEqual(v["Ventas totales"], S.q("SELECT SUM(total) t FROM ventas")[0]["t"], 1)
        self.assertGreaterEqual(len(k["kpis"]), 6)
        with self.assertRaises(ValueError): S.kpis("2026-12-31", "2026-01-01")
    def test_agente_inventario_marca_agotados(self):
        r = A.agente_inventario()["recomendaciones"]
        self.assertTrue(any(x["prioridad"] == "CRÍTICA" for x in r)); self.assertTrue(all(x["stock"] <= x["stock_min"] for x in r))
    def test_agente_comercial_consume_inventario(self):
        self.assertIn("consume_de", A.agente_comercial()["interaccion"])
    def test_chatbot(self):
        self.assertIn("Ventas totales", A.chat("¿Cuáles son las ventas totales?")["respuesta"])
        self.assertEqual(A.chat("¿Cuál es la capital de Francia?")["fuente"], "ninguna")
        with self.assertRaises(ValueError): A.chat("  ")
if __name__ == "__main__": unittest.main()
