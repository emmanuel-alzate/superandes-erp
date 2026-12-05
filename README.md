# SuperAndes ERP — Sistema de información inteligente para una cadena de supermercados (ficticia)
ERP (inventario, ventas, compras a proveedores) con dashboard de KPI, chatbot y dos agentes de IA.
Escenario A del taller. **Todos los datos son ficticios.**

## Requisitos
Python 3.10+ (solo librería estándar, no hay que instalar paquetes). Internet solo para cargar Chart.js desde cdnjs.

## Ejecución
```bash
git clone <URL_DEL_REPO> && cd supermercado
cp .env.example .env        # opcional: agregar ANTHROPIC_API_KEY para redacción con LLM
python db.py                # crea supermercado.db con datos de demostración (opcional: server.py lo hace solo)
python server.py            # abre http://localhost:8000
python -m unittest discover -s tests -v   # pruebas
```
Para activar el LLM: `export ANTHROPIC_API_KEY=...` antes de `python server.py` (nunca subir la clave al repositorio). Sin clave, chatbot y agentes funcionan con reglas/plantillas.

## Arquitectura
`db.py` (esquema + seed) · `services.py` (CRUD, flujo venta/pedido, KPI) · `agents.py` (2 agentes + chatbot) · `server.py` (API REST) · `static/index.html` (UI).
Flujos de negocio: **venta** (valida stock → descuenta inventario → audita) y **pedido a proveedor** (crear → recibir → aumenta stock).
Agentes: *Analista de inventario* (reposición priorizada) y *Analista comercial* (tendencias y acciones; consume la salida del primero).
Chatbot: interpreta la pregunta, llama funciones de negocio/agentes y, si no hay datos, lo dice explícitamente.
KPI (8): ventas totales, ticket promedio, margen bruto, nivel de agotamiento, baja rotación, cumplimiento de pedidos, clientes recurrentes, rotación de inventario (cada tarjeta muestra fórmula, periodo y fuente).

## Modelo de datos
sucursales, proveedores, productos, clientes, ventas → venta_items, pedidos, auditoria (ver `db.py`).

## Limitaciones
Sin autenticación; rotación usa inventario actual como aproximación; el NLU del chatbot es por palabras clave (el LLM solo redacta). Recomendaciones de IA requieren validación humana.
