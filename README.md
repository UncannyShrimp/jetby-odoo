# Jetby Shipping for Odoo 19 (`delivery_jetby`)

Módulo oficial de **Jetby** (`https://jetby.app`) para **Odoo 19** (compatible con **Odoo.sh** y **Odoo On-Premise**). Permite cotizar envíos multi-carrier en Ecuador, verificar direcciones exactas, generar guías y etiquetas PDF automáticamente, manejar pagos contra entrega (COD) y recibir actualizaciones de tracking en tiempo real.

> **Seguridad:** Este repositorio **no contiene ninguna API Key ni secreto**. Cada cliente configura su propia `X-Api-Key` directamente dentro de la base de datos de su Odoo.

---

## 1. Requisitos previos
* **Odoo 19.0** (Community o Enterprise en **Odoo.sh** o **On-Premise**; no aplica para Odoo Online SaaS puro).
* Una cuenta activa en **Jetby** (`https://jetby.app`) con una **API Key** generada en **Integraciones** (`https://jetby.app/integraciones`).

---

## 2. Instructivo de Instalación

### Opción A: En Odoo.sh
1. Agrega este repositorio como submódulo en tu repositorio de Odoo.sh (o copia la carpeta `delivery_jetby/` en la raíz de tu rama):
   ```bash
   git submodule add -b 19.0 <URL_DE_ESTE_REPOSITORIO> delivery_jetby_repo
   ```
   *(O copia directamente `delivery_jetby/` en la raíz del repositorio).*
2. Haz `git push` a tu rama de Odoo.sh y espera a que termine el build.
3. En Odoo, ve a **Ajustes → Activar modo desarrollador**.
4. Ve a **Aplicaciones → Actualizar lista de aplicaciones**.
5. Busca **`Jetby Shipping`** y haz clic en **Instalar / Activar**.

### Opción B: En Odoo On-Premise / Docker
1. Copia la carpeta `delivery_jetby/` dentro de tu carpeta de `extra-addons` (`addons-path`).
2. Reinicia el servicio de Odoo.
3. Activa el **Modo desarrollador**, actualiza la lista de aplicaciones en **Aplicaciones**, busca **`Jetby Shipping`** e instálalo.

---

## 3. Configuración Inicial (una sola vez)

1. Abre la app **Jetby** en el menú principal (App Switcher) y entra a **Configuración**.
2. Crea o abre el método de envío **JETBY**:
   * **Proveedor:** `Jetby`
   * **Producto de entrega:** selecciona o crea un producto de **tipo Servicio** (ej. `Envío Jetby` — *nunca uses un producto físico con lotes*).
   * **Nivel de integración:** `Obtener tarifas y crear envío`.
3. En la pestaña **Jetby Configuration**:
   * **Jetby API Key:** pega la clave generada en `https://jetby.app/integraciones`.
   * Haz clic en **Probar Conexión Jetby** para confirmar que la API responde correctamente.
   * Haz clic en **Sincronizar Bodegas** para cargar tus bodegas registradas en Jetby por nombre.
   * Selecciona tu **Bodega Jetby por Defecto** y/o llena **Ciudad de Origen por Defecto** y **Dirección de Origen por Defecto**, y presiona **Verificar Dirección/Ciudad en Jetby**.
4. *(Opcional)* En **Jetby → Almacenes (Origen)**, verifica que el contacto de cada almacén de Odoo tenga su **Ciudad** y **Calle** configuradas y asígnale su **Bodega Jetby**.

---

## 4. Cómo hacer envíos paso a paso

### Flujo recomendado: Desde un Pedido de Venta
1. Ve a **Jetby → Pedidos → Nuevo** (o desde *Ventas*).
2. Selecciona el **Cliente** (debe tener **Calle exacta**, **Ciudad** y **Teléfono** de mínimo 7 dígitos).
3. Agrega los productos (cada producto físico debe tener **Peso > 0** y **Volumen > 0** en su pestaña *Inventario*).
4. *(Opcional)* En la cabecera del pedido, marca según el caso:
   * **Pago Contra Entrega (COD):** el courier cobra el total al entregar.
   * **Cliente paga solo el envío:** el courier cobra únicamente el valor del flete al entregar.
5. Haz clic en **Agregar envío** → selecciona **JETBY** → **Obtener tarifa** → **Agregar**.
6. Haz clic en **Confirmar**.
7. Entra al botón inteligente **Entrega** (`OUT/...`), verifica el stock (y asigna lote si el producto usa trazabilidad) y haz clic en **Validar**.
   * Odoo verificará la dirección de origen y destino contra Jetby, creará la guía, guardará el número de tracking y adjuntará la **etiqueta PDF** en el chatter.

### Herramientas adicionales en la app **Jetby**
* **Cotizador Rápido:** compara tarifas de todas las transportadoras (Servientrega, Laar, Gintracom, etc.) verificando ciudades/direcciones antes de vender.
* **Productos (Peso, Origen y Sync):** revisa peso/volumen de tu catálogo y sincroniza productos hacia Jetby con el botón **Sincronizar con Jetby**.
* **Envíos:** consulta el estado de todas las guías creadas (`Jetby Status`) o fuerza una actualización con **Sync Jetby Status**.
