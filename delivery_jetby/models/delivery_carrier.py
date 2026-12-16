import json
import logging
import requests
from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class DeliveryCarrier(models.Model):
    _inherit = 'delivery.carrier'

    delivery_type = fields.Selection(
        selection_add=[('jetby', 'Jetby')],
        ondelete={'jetby': 'set default'},
    )

    jetby_api_url = fields.Char(
        string='URL de la API Jetby',
        default='https://jetby.app/api/public/v1',
        help='URL base de la API pública de Jetby (por defecto: https://jetby.app/api/public/v1).',
    )
    jetby_api_key = fields.Char(
        string='Jetby API Key',
        copy=False,
        help='Clave API generada en tu cuenta de Jetby (https://jetby.app/integraciones).',
    )
    jetby_webhook_secret = fields.Char(
        string='Webhook Secret (HMAC)',
        copy=False,
        help='Secreto HMAC configurado en Jetby para validar notificaciones de estado en tiempo real.',
    )
    jetby_carrier_code = fields.Selection(
        selection=[
            ('', 'Automático (Más económica disponible)'),
            ('laar', 'Laar Courier'),
            ('servientrega', 'Servientrega'),
            ('gintracom', 'Gintracom'),
            ('tramaco', 'Tramaco'),
            ('yobel', 'Yobel'),
            ('delivereo', 'Delivereo'),
            ('expres', 'Pickly / Expres'),
        ],
        string='Transportadora Preferida',
        default='',
        help='Déjalo en Automático para elegir siempre la transportadora más económica con cobertura.',
    )
    jetby_warehouse_id = fields.Many2one(
        'jetby.warehouse',
        string='Bodega Jetby por Defecto',
        help='Selecciona la bodega registrada en Jetby. Usa "Sincronizar Bodegas" para cargar tus bodegas desde Jetby.',
    )
    jetby_bodega_id = fields.Integer(
        string='Jetby Bodega ID',
        related='jetby_warehouse_id.jetby_id',
        readonly=True,
    )
    jetby_default_origin_city = fields.Char(
        string='Ciudad de Origen por Defecto',
        default='',
        help='Ciudad/cantón de respaldo si el Almacén y la Compañía en Odoo no tienen ciudad configurada.',
    )
    jetby_default_origin_address = fields.Char(
        string='Dirección de Origen por Defecto',
        default='',
        help='Dirección exacta de recogida/origen (calle principal, número y referencia) usada como respaldo.',
    )
    jetby_origin_verified_label = fields.Char(
        string='Validación de Origen',
        readonly=True,
        copy=False,
        help='Resultado de la última verificación contra el catálogo de cobertura de Jetby.',
    )
    jetby_cod_enabled = fields.Boolean(
        string='Pago Contra Entrega (COD)',
        default=False,
        help='Activa el cobro contra entrega (con_recaudo) para los envíos generados con este método.',
    )

    @api.onchange('product_id', 'delivery_type')
    def _onchange_jetby_product_id(self):
        for rec in self:
            if rec.delivery_type == 'jetby' and rec.product_id and rec.product_id.type != 'service':
                return {
                    'warning': {
                        'title': _('Producto de entrega recomendado: Servicio'),
                        'message': _(
                            'El producto "%s" es de tipo físico/almacenable. Para "Producto de entrega" en Jetby '
                            'debes usar un producto tipo "Servicio" (ej. "Envío Jetby") para que Odoo no pida stock ni lotes al cotizar.',
                            rec.product_id.display_name,
                        ),
                    }
                }

    @api.onchange('jetby_warehouse_id')
    def _onchange_jetby_warehouse_id(self):
        for rec in self:
            if rec.jetby_warehouse_id:
                if rec.jetby_warehouse_id.address:
                    rec.jetby_default_origin_address = rec.jetby_warehouse_id.address
                if rec.jetby_warehouse_id.geo_id:
                    rec.jetby_origin_verified_label = (
                        f'✓ Bodega Jetby "{rec.jetby_warehouse_id.name}" (geo_id: {rec.jetby_warehouse_id.geo_id})'
                    )

    def _jetby_headers(self):
        self.ensure_one()
        if not self.jetby_api_key:
            raise UserError(_(
                'Jetby API Key is not configured on "%s". '
                'Generate one at https://jetby.app/integraciones and paste it here.',
                self.name,
            ))
        return {
            'X-Api-Key': self.jetby_api_key.strip(),
            'Content-Type': 'application/json',
        }

    def _jetby_request(self, method, endpoint, payload=None, params=None, raw=False, timeout=20):
        self.ensure_one()
        base_url = (self.jetby_api_url or 'https://jetby.app/api/public/v1').rstrip('/')
        url = f'{base_url}/{endpoint.lstrip("/")}'
        headers = self._jetby_headers()
        if self.debug_logging:
            self.log_xml(f'JETBY REQUEST {method} {url}\nParams: {params}\nPayload: {json.dumps(payload) if payload else None}', 'jetby_request')
        try:
            resp = requests.request(
                method=method,
                url=url,
                headers=headers,
                json=payload,
                params=params,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            _logger.warning('Jetby API connection error on %s: %s', endpoint, exc)
            raise UserError(_('Could not connect to Jetby API: %s', exc)) from exc

        if self.debug_logging and not raw:
            self.log_xml(f'JETBY RESPONSE {resp.status_code} {url}\n{resp.text[:2000]}', 'jetby_response')

        if not (200 <= resp.status_code < 300):
            try:
                err_data = resp.json()
                msg = err_data.get('message') or err_data.get('error') or resp.text
            except ValueError:
                msg = resp.text
            raise UserError(_('Jetby API error (%s): %s', resp.status_code, msg))

        return resp.content if raw else resp.json()

    def action_jetby_sync_warehouses(self):
        self.ensure_one()
        data = self._jetby_request('GET', 'warehouses')
        rows = data.get('data') if isinstance(data, dict) else data
        if not isinstance(rows, list):
            rows = []

        WhModel = self.env['jetby.warehouse']
        synced = 0
        first_rec = False
        for row in rows:
            bod_id = row.get('bod_id') or row.get('id')
            if not bod_id:
                continue
            vals = {
                'jetby_id': int(bod_id),
                'name': row.get('bod_nombre') or row.get('nombre') or f'Bodega #{bod_id}',
                'address': row.get('bod_direccion') or row.get('direccion') or '',
                'reference': row.get('bod_referencia') or '',
                'geo_id': int(row.get('bod_geo_id') or 0),
                'contact_name': row.get('bod_contacto_nombre') or '',
                'contact_phone': row.get('bod_contacto_telefono') or '',
            }
            existing = WhModel.search([('jetby_id', '=', int(bod_id))], limit=1)
            if existing:
                existing.write(vals)
                rec = existing
            else:
                rec = WhModel.create(vals)
            if not first_rec:
                first_rec = rec
            synced += 1

        if first_rec and not self.jetby_warehouse_id:
            self.jetby_warehouse_id = first_rec.id
            if first_rec.address and not self.jetby_default_origin_address:
                self.jetby_default_origin_address = first_rec.address

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Bodegas Sincronizadas'),
                'message': _('Se sincronizaron %s bodega(s) desde Jetby. Ya puedes elegirlas por nombre.', synced),
                'type': 'success',
                'sticky': False,
            },
        }

    def _jetby_verify_address(self, address, city, role_label='Dirección'):
        self.ensure_one()
        addr = (address or '').strip()
        cty = (city or '').strip()
        if not cty:
            raise UserError(_('%s: falta la ciudad.', role_label))
        if not addr or len(addr) < 4:
            raise UserError(_('%s: ingresa una dirección exacta (calle principal y número/referencia).', role_label))
        res = self._jetby_request('POST', 'addresses/verify', payload={'direccion': addr, 'ciudad': cty})
        if not res.get('valida'):
            raise UserError(_('%s: %s', role_label, res.get('mensaje') or _('Dirección no válida.')))
        return res

    def action_jetby_verify_origin(self):
        self.ensure_one()
        city = (self.jetby_default_origin_city or '').strip()
        if not city and self.jetby_warehouse_id and self.jetby_warehouse_id.address:
            city = self.jetby_warehouse_id.address.split(',')[-2].strip() if ',' in self.jetby_warehouse_id.address else ''

        if not city:
            raise UserError(_('Escribe primero la Ciudad de Origen por Defecto (ej. Quito, Guayaquil, Cuenca) para verificarla en Jetby.'))

        addr = (self.jetby_default_origin_address or '').strip()
        if addr:
            res = self._jetby_verify_address(addr, city, role_label='Origen por defecto')
            formatted = res.get('direccion_formateada') or addr
            geo_id = res.get('geo_id')
            self.jetby_default_origin_address = formatted
            self.jetby_origin_verified_label = f'✓ Verificada: {formatted} (geo_id: {geo_id})'
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Dirección de Origen Verificada'),
                    'message': self.jetby_origin_verified_label,
                    'type': 'success',
                    'sticky': False,
                },
            }

        data = self._jetby_request('GET', 'locations/search', params={'q': city, 'limit': 3})
        results = data if isinstance(data, list) else data.get('localidades') or data.get('results') or data.get('data') or []
        if not results:
            self.jetby_origin_verified_label = f'✗ No encontrada en Jetby: "{city}"'
            raise UserError(_('Jetby no encontró la ciudad "%s". Verifica el nombre del cantón/ciudad.', city))

        best = results[0]
        geo_id = best.get('geo_id') or best.get('id')
        display = best.get('display_name') or best.get('nombre') or city
        self.jetby_origin_verified_label = f'✓ Ciudad verificada: {display} (geo_id: {geo_id}) — Agrega calle exacta para verificarla'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Ciudad Verificada en Jetby'),
                'message': self.jetby_origin_verified_label,
                'type': 'warning',
                'sticky': False,
            },
        }

    def _jetby_resolve_origin(self, warehouse, company):
        self.ensure_one()
        warnings = []
        wh_city = warehouse.partner_id.city.strip() if (warehouse and warehouse.partner_id and warehouse.partner_id.city) else ''
        comp_city = company.city.strip() if (company and company.city) else ''
        default_city = self.jetby_default_origin_city.strip() if self.jetby_default_origin_city else ''

        if wh_city:
            origin_city = wh_city
        elif comp_city:
            origin_city = comp_city
            wh_name = warehouse.display_name if warehouse else _('N/A')
            warnings.append(_(
                'El almacén "%s" no tiene ciudad en su dirección; usando ciudad de la Compañía "%s".',
                wh_name, comp_city,
            ))
        elif default_city:
            origin_city = default_city
            warnings.append(_(
                'Ni el Almacén ni la Compañía tienen ciudad; usando Ciudad de Origen por Defecto "%s".',
                default_city,
            ))
        else:
            wh_name = warehouse.display_name if warehouse else _('Almacén')
            raise UserError(_(
                'No hay ciudad de origen configurada para Jetby. '
                'Configura la ciudad en el Almacén "%s" (Jetby > Almacenes), en tu Compañía, '
                'o en "Ciudad de Origen por Defecto" dentro de Configuración Jetby.',
                wh_name,
            ))

        bodega_id = (
            (warehouse.jetby_warehouse_id.jetby_id if warehouse and warehouse.jetby_warehouse_id else 0)
            or (self.jetby_warehouse_id.jetby_id if self.jetby_warehouse_id else 0)
        )
        return origin_city, bodega_id, warnings

    def _jetby_weight_to_kg(self, weight):
        if not weight:
            return 0.0
        weight_uom = self.env['product.template']._get_weight_uom_id_from_ir_config_parameter()
        kg_uom = self.env.ref('uom.product_uom_kgm')
        if weight_uom and kg_uom and weight_uom != kg_uom:
            return weight_uom._compute_quantity(weight, kg_uom)
        return float(weight)

    def _jetby_compute_order_weight(self, order):
        total_kg = 0.0
        invalid_products = []
        for line in order.order_line:
            if line.is_delivery or not line.product_id or line.product_id.type == 'service':
                continue
            qty = max(float(line.product_uom_qty or 0.0), 0.0)
            if qty <= 0:
                continue
            unit_kg = self._jetby_weight_to_kg(line.product_id.weight)
            unit_vol = float(line.product_id.volume or 0.0)
            missing = []
            if unit_kg <= 0:
                missing.append(_('Peso = 0'))
            if unit_vol <= 0:
                missing.append(_('Volumen = 0'))
            if missing:
                invalid_products.append(f'{line.product_id.display_name} ({", ".join(missing)})')
            total_kg += unit_kg * qty

        if invalid_products:
            raise UserError(_(
                'Los siguientes productos no tienen Peso o Volumen válidos en Odoo:\n- %s\n\n'
                'Por favor actualiza el Peso y el Volumen (> 0) en la pestaña Inventario de cada producto antes de cotizar con Jetby.',
                '\n- '.join(invalid_products),
            ))
        return max(round(total_kg, 3), 0.01), []

    def _jetby_compute_picking_weight(self, picking):
        total_kg = 0.0
        invalid_products = []
        for move in picking.move_ids:
            if not move.product_id or move.product_id.type == 'service':
                continue
            qty = max(float(move.product_uom_qty or 0.0), 0.0)
            if qty <= 0:
                continue
            unit_kg = self._jetby_weight_to_kg(move.product_id.weight)
            unit_vol = float(move.product_id.volume or 0.0)
            missing = []
            if unit_kg <= 0:
                missing.append(_('Peso = 0'))
            if unit_vol <= 0:
                missing.append(_('Volumen = 0'))
            if missing:
                invalid_products.append(f'{move.product_id.display_name} ({", ".join(missing)})')
            total_kg += unit_kg * qty

        if invalid_products:
            raise UserError(_(
                'Los siguientes productos no tienen Peso o Volumen válidos en Odoo:\n- %s\n\n'
                'Por favor actualiza el Peso y el Volumen (> 0) en la pestaña Inventario de cada producto antes de crear la guía en Jetby.',
                '\n- '.join(invalid_products),
            ))

        if picking.shipping_weight and picking.shipping_weight > 0:
            return max(round(self._jetby_weight_to_kg(picking.shipping_weight), 3), 0.01), []
        return max(round(total_kg, 3), 0.01), []

    def _jetby_resolve_geo_id(self, city_name):
        self.ensure_one()
        if not city_name:
            raise UserError(_('Se requiere el nombre de la ciudad para buscar su ID en Jetby.'))
        data = self._jetby_request('GET', 'locations/search', params={'q': city_name.strip(), 'limit': 5})
        results = data if isinstance(data, list) else data.get('localidades') or data.get('results') or data.get('data') or []
        if not results:
            raise UserError(_(
                'Jetby no encontró la ciudad "%s". Verifica el nombre de la ciudad en el Almacén o Cliente.',
                city_name,
            ))
        first = results[0]
        geo_id = first.get('geo_id') or first.get('id')
        if not geo_id:
            raise UserError(_('Respuesta inválida de ubicación de Jetby para "%s".', city_name))
        return int(geo_id)

    def _jetby_pick_quote(self, origen, destino, peso_kg, valor_mercancia, con_cod, carrier_override=None):
        self.ensure_one()
        target_carrier = carrier_override or self.jetby_carrier_code
        payload = {
            'origen_nombre': origen,
            'destino_nombre': destino,
            'peso_kg': max(float(peso_kg or 1.0), 0.1),
            'con_cod': bool(con_cod),
            'valor_mercancia': float(valor_mercancia or 0.0),
        }
        if target_carrier:
            payload['carriers'] = [target_carrier]

        data = self._jetby_request('POST', 'quote', payload=payload)
        cotizaciones = data.get('cotizaciones') or []
        disponibles = [c for c in cotizaciones if c.get('con_cobertura', True)]
        if not disponibles:
            raise UserError(_('Ninguna transportadora de Jetby tiene cobertura de %s a %s.', origen, destino))

        if target_carrier:
            for c in disponibles:
                if c.get('carrier_codigo') == target_carrier:
                    return c
        return disponibles[0]

    def _jetby_sync_agencies_for_city(self, city, carrier_code=''):
        self.ensure_one()
        params = {'city': city.strip()}
        if carrier_code and carrier_code in ('laar', 'servientrega'):
            params['carrier'] = carrier_code
        data = self._jetby_request('GET', 'agencies', params=params)
        oficinas = data.get('oficinas') or []
        Agency = self.env['jetby.agency']
        count = 0
        for row in oficinas:
            ag_id = row.get('id')
            if not ag_id:
                continue
            c_code = (row.get('transportadora') or carrier_code or '').lower()
            vals = {
                'jetby_id': int(ag_id),
                'carrier_code': c_code,
                'name': row.get('nombre') or f'Agencia #{ag_id}',
                'city': row.get('ciudad') or city,
                'address': row.get('direccion') or '',
                'schedule': row.get('horario') or '',
                'phone': row.get('telefono') or '',
                'supports_cod': bool(row.get('admite_contra_entrega', False)),
            }
            existing = Agency.search([('jetby_id', '=', int(ag_id)), ('carrier_code', '=', c_code)], limit=1)
            if existing:
                existing.write(vals)
            else:
                Agency.create(vals)
            count += 1
        return count

    def action_jetby_test_connection(self):
        self.ensure_one()
        data = self._jetby_request('GET', 'ping')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Conexión Exitosa con Jetby'),
                'message': _('Conectado a Jetby API (scopes: %s)', ', '.join(data.get('scopes', []))),
                'type': 'success',
                'sticky': False,
            },
        }

    def _jetby_open_carrier_select_wizard(self, origen, destino, peso_kg, valor_mercancia, con_cod, sale_order=None, picking=None):
        self.ensure_one()
        payload = {
            'origen_nombre': origen,
            'destino_nombre': destino,
            'peso_kg': max(float(peso_kg or 1.0), 0.1),
            'con_cod': bool(con_cod),
            'valor_mercancia': float(valor_mercancia or 0.0),
        }
        data = self._jetby_request('POST', 'quote', payload=payload)
        cotizaciones = [c for c in (data.get('cotizaciones') or []) if c.get('con_cobertura', True)]
        if not cotizaciones:
            raise UserError(_('Ninguna transportadora de Jetby tiene cobertura de %s a %s.', origen, destino))

        lines = []
        for q in cotizaciones:
            d = q.get('desglose') or {}
            lines.append((0, 0, {
                'carrier_codigo': q.get('carrier_codigo', ''),
                'carrier_nombre': q.get('carrier_nombre', ''),
                'tipo_trayecto': q.get('tipo_trayecto') or '',
                'flete': float(d.get('flete', 0.0)),
                'seguro': float(d.get('seguro', 0.0)),
                'cod_fee': float(d.get('cod', 0.0)),
                'total': float(d.get('total', 0.0)),
            }))
        wiz = self.env['jetby.carrier.select.wizard'].create({
            'sale_order_id': sale_order.id if sale_order else False,
            'picking_id': picking.id if picking else False,
            'origin_city': origen,
            'destination_city': destino,
            'weight_kg': peso_kg,
            'cod_enabled': bool(con_cod),
            'line_ids': lines,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Elegir Transportadora Jetby'),
            'res_model': 'jetby.carrier.select.wizard',
            'res_id': wiz.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def jetby_rate_shipment(self, order):
        self.ensure_one()
        destino = (order.partner_shipping_id.city or order.partner_id.city or '').strip()
        if not destino:
            return {
                'success': False,
                'price': 0.0,
                'error_message': _(
                    'La dirección de envío del cliente (%s) debe tener Ciudad para cotizar con Jetby.',
                    order.partner_shipping_id.display_name or order.partner_id.display_name,
                ),
                'warning_message': False,
            }

        try:
            origen, _bodega_id, origin_warnings = self._jetby_resolve_origin(order.warehouse_id, order.company_id)
            peso_kg, weight_warnings = self._jetby_compute_order_weight(order)
            con_cod = bool(order.jetby_cod_enabled or order.jetby_charge_shipping_only or self.jetby_cod_enabled)
            quote = self._jetby_pick_quote(
                origen=origen,
                destino=destino,
                peso_kg=peso_kg,
                valor_mercancia=order.amount_total,
                con_cod=con_cod,
                carrier_override=order.jetby_carrier_code,
            )
            total = float((quote.get('desglose') or {}).get('total', 0.0))
            carrier_name = quote.get('carrier_nombre') or quote.get('carrier_codigo')
            notes = [_('Cotizado vía Jetby (%s): %s → %s (%.2f kg)', carrier_name, origen, destino, peso_kg)]
            notes.extend(origin_warnings)
            notes.extend(weight_warnings)
            return {
                'success': True,
                'price': total,
                'error_message': False,
                'warning_message': ' | '.join(notes),
            }
        except UserError as exc:
            return {
                'success': False,
                'price': 0.0,
                'error_message': str(exc),
                'warning_message': False,
            }

    def _jetby_validate_picking(self, picking):
        self.ensure_one()
        if picking.picking_type_code != 'outgoing':
            raise UserError(_(
                'Solo se pueden validar envíos de Jetby en Órdenes de entrega (outgoing). '
                'La operación actual "%s" es de tipo "%s".',
                picking.picking_type_id.display_name, picking.picking_type_code,
            ))
        partner = picking.partner_id
        if not partner.city:
            raise UserError(_(
                'El destinatario "%s" debe tener Ciudad en su dirección para validar el envío en Jetby.',
                partner.name,
            ))
        phone = (partner.phone or '').strip()
        if len(phone) < 7:
            raise UserError(_(
                'El destinatario "%s" debe tener un teléfono válido (mínimo 7 dígitos) para Jetby.',
                partner.name,
            ))

        warehouse = picking.picking_type_id.warehouse_id
        origen_city, bodega_id, origin_warnings = self._jetby_resolve_origin(warehouse, picking.company_id)
        destino_city = partner.city.strip()

        wh_street = ' '.join(filter(None, [
            warehouse.partner_id.street if warehouse and warehouse.partner_id else '',
            warehouse.partner_id.street2 if warehouse and warehouse.partner_id else '',
        ])).strip()
        origen_street = wh_street or (self.jetby_default_origin_address or '').strip()
        if not origen_street:
            raise UserError(_(
                'Falta la dirección exacta de origen en el Almacén "%s" (Jetby > Almacenes) o en Dirección de Origen por Defecto (Jetby > Configuración).',
                warehouse.display_name if warehouse else 'Principal',
            ))

        origen_phone = (
            (warehouse.partner_id.phone if warehouse and warehouse.partner_id else '')
            or (picking.company_id.phone if picking.company_id else '')
            or (warehouse.jetby_warehouse_id.contact_phone if warehouse and warehouse.jetby_warehouse_id else '')
            or (self.jetby_warehouse_id.contact_phone if self.jetby_warehouse_id else '')
            or ''
        ).strip()
        origen_digits = ''.join(ch for ch in origen_phone if ch.isdigit())
        if len(origen_digits) < 7:
            raise UserError(_(
                'Falta el teléfono de origen (mínimo 7 dígitos). Configúralo en el contacto del Almacén "%s" (Jetby > Almacenes > Dirección) o en tu Compañía.',
                warehouse.display_name if warehouse else 'Principal',
            ))

        destino_street = ' '.join(filter(None, [partner.street, partner.street2])).strip()
        if not destino_street:
            raise UserError(_(
                'El destinatario "%s" debe tener una dirección exacta (calle) para validar el envío.',
                partner.name,
            ))

        orig_ver = self._jetby_verify_address(origen_street, origen_city, role_label='Dirección de Origen')
        dest_ver = self._jetby_verify_address(destino_street, destino_city, role_label='Dirección de Entrega')

        peso_kg, weight_warnings = self._jetby_compute_picking_weight(picking)
        sale_order = picking.sale_id
        if sale_order:
            valor_mercancia = sale_order.amount_total
        else:
            valor_mercancia = sum(
                float(m.product_id.lst_price or 0.0) * max(float(m.product_uom_qty or 0.0), 0.0)
                for m in picking.move_ids
                if m.product_id and m.product_id.type != 'service'
            ) or 10.0

        charge_shipping_only = bool(
            picking.jetby_charge_shipping_only or (sale_order and sale_order.jetby_charge_shipping_only)
        )
        con_cod = bool(
            picking.jetby_cod_enabled
            or (sale_order and sale_order.jetby_cod_enabled)
            or charge_shipping_only
            or self.jetby_cod_enabled
        )
        carrier_override = picking.jetby_carrier_code or (sale_order and sale_order.jetby_carrier_code) or None
        delivery_mode = picking.jetby_delivery_mode or (sale_order and sale_order.jetby_delivery_mode) or 'domicilio'
        agency = picking.jetby_agency_id or (sale_order and sale_order.jetby_agency_id)

        if delivery_mode == 'agencia' and not agency:
            raise UserError(_(
                'Elegiste "Retiro en Agencia". Haz clic en "Cargar Agencias Jetby" y selecciona una agencia antes de validar/generar.'
            ))

        quote = self._jetby_pick_quote(
            origen=origen_city,
            destino=destino_city,
            peso_kg=peso_kg,
            valor_mercancia=valor_mercancia,
            con_cod=con_cod,
            carrier_override=agency.carrier_code if (delivery_mode == 'agencia' and agency and agency.carrier_code) else carrier_override,
        )
        carrier_codigo = quote.get('carrier_codigo')
        valor_flete = float((quote.get('desglose') or {}).get('total', 0.0))

        return {
            'partner': partner,
            'phone': phone,
            'origen_phone': origen_phone,
            'origen_city': origen_city,
            'destino_city': destino_city,
            'bodega_id': bodega_id,
            'orig_ver': orig_ver,
            'dest_ver': dest_ver,
            'origen_dir_final': orig_ver.get('direccion_formateada') or origen_street,
            'destino_dir_final': dest_ver.get('direccion_formateada') or destino_street,
            'peso_kg': peso_kg,
            'valor_mercancia': valor_mercancia,
            'charge_shipping_only': charge_shipping_only,
            'con_cod': con_cod,
            'carrier_codigo': carrier_codigo,
            'valor_flete': valor_flete,
            'delivery_mode': delivery_mode,
            'agency': agency,
            'origin_warnings': origin_warnings,
            'weight_warnings': weight_warnings,
        }

    def jetby_send_shipping(self, pickings):
        """
        Called by Odoo on Validate: ONLY validates addresses, weight/volume,
        agency and carrier coverage WITHOUT creating or generating a guide in Jetby.
        """
        self.ensure_one()
        res = []
        for picking in pickings:
            info = self._jetby_validate_picking(picking)
            msg = _(
                '✓ Validado (%s): %s → %s | %.2f kg | Flete est. $%.2f (Pendiente de Generar Guía)',
                info['carrier_codigo'], info['origen_city'], info['destino_city'], info['peso_kg'], info['valor_flete'],
            )
            picking.write({
                'jetby_validation_ok': True,
                'jetby_validation_msg': msg,
            })
            picking.message_post(
                body=_('%s\nUsa el botón "Generar Guía Jetby" cuando desees emitir la guía.', msg)
            )
            res.append({
                'exact_price': info['valor_flete'],
                'tracking_number': '',
            })
        return res

    def _jetby_generate_guide_for_picking(self, picking):
        self.ensure_one()
        info = self._jetby_validate_picking(picking)
        partner = info['partner']
        origen_geo_id = info['orig_ver'].get('geo_id') or self._jetby_resolve_geo_id(info['origen_city'])
        destino_geo_id = info['dest_ver'].get('geo_id') or self._jetby_resolve_geo_id(info['destino_city'])

        items = []
        for move in picking.move_ids:
            if move.product_id and move.product_id.type != 'service':
                items.append({
                    'descripcion': move.product_id.display_name[:100],
                    'cantidad': int(max(move.product_uom_qty, 1)),
                    'precio_unitario': float(move.product_id.lst_price or 1.0),
                })
        contenido = ', '.join(i['descripcion'] for i in items)[:150] or picking.name

        if info['charge_shipping_only']:
            valor_cobrar = info['valor_flete']
        elif info['con_cod']:
            valor_cobrar = float(info['valor_mercancia'])
        else:
            valor_cobrar = 0.0

        payload = {
            'origen_geo_id': origen_geo_id,
            'destino_geo_id': destino_geo_id,
            'origen_nombre': info['origen_city'],
            'origen_direccion': info['origen_dir_final'],
            'origen_telefono': info['origen_phone'],
            'destino_nombre': partner.name,
            'destino_direccion': info['destino_dir_final'],
            'destino_telefono': info['phone'],
            'carrier_id': info['carrier_codigo'],
            'peso_kg': float(info['peso_kg']),
            'valor_declarado': float(info['valor_mercancia']),
            'valor_flete': info['valor_flete'],
            'con_recaudo': info['con_cod'],
            'valor_cobrar': valor_cobrar,
            'contenido': contenido,
            'items': items,
            'tipo_entrega': info['delivery_mode'],
        }
        if info['delivery_mode'] == 'agencia' and info['agency']:
            if info['agency'].carrier_code == 'servientrega':
                payload['servientrega_oficina_id'] = info['agency'].jetby_id
            elif info['agency'].carrier_code == 'laar':
                payload['laar_agencia_id'] = info['agency'].jetby_id

        if info['dest_ver'].get('lat') is not None and info['dest_ver'].get('lng') is not None:
            payload['destino_lat'] = info['dest_ver']['lat']
            payload['destino_lng'] = info['dest_ver']['lng']
        if partner.vat:
            payload['destino_identificacion'] = partner.vat.strip()
        if info['bodega_id']:
            payload['origen_bodega_id'] = info['bodega_id']

        created = self._jetby_request('POST', 'shipments', payload=payload)
        ped_id = int(created.get('ped_id') or created.get('pedido_id') or 0)
        guia_id = int(created.get('guia_id') or 0)
        guia_numero = created.get('guia_numero') or created.get('ped_codigo_interno') or ''
        estado = created.get('ped_estado') or 'Pendiente Creación'

        if ped_id:
            gen = self._jetby_request('POST', f'shipments/{ped_id}/generate', payload={})
            guia_id = int(gen.get('guia_id') or guia_id or 0)
            guia_numero = gen.get('guia_numero') or guia_numero
            estado = gen.get('estado') or 'Generada'

        picking.write({
            'jetby_pedido_id': ped_id or False,
            'jetby_guia_id': guia_id or False,
            'carrier_tracking_ref': guia_numero,
            'jetby_estado': estado,
            'jetby_last_sync': fields.Datetime.now(),
        })

        picking.message_post(
            body=_('Guía Jetby generada (%s): Origen [%s] → Destino [%s]', guia_numero or ped_id, info['origen_dir_final'], info['destino_dir_final'])
        )
        all_warnings = info['origin_warnings'] + info['weight_warnings']
        if all_warnings:
            picking.message_post(body='Jetby Aviso: ' + ' | '.join(all_warnings))

        if guia_id or ped_id:
            picking._jetby_attach_label(self, guia_id or ped_id, guia_numero)
        return guia_numero

    def jetby_get_tracking_link(self, picking):
        self.ensure_one()
        if not picking.carrier_tracking_ref:
            return False
        return f'https://jetby.app/seguimiento?guia={picking.carrier_tracking_ref}'

    def jetby_cancel_shipment(self, pickings):
        for picking in pickings:
            picking.message_post(
                body=_('Solicitud de cancelación. Nota: anula la guía %s directamente en Jetby si ya fue despachada.', picking.carrier_tracking_ref or '')
            )
