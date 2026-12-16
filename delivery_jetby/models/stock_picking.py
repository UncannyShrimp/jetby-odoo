import base64
import logging
from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    jetby_carrier_code = fields.Selection(
        selection=[
            ('', 'Automático / Configurado en Método'),
            ('laar', 'Laar Courier'),
            ('servientrega', 'Servientrega'),
            ('gintracom', 'Gintracom'),
            ('tramaco', 'Tramaco'),
            ('yobel', 'Yobel'),
            ('delivereo', 'Delivereo'),
            ('expres', 'Pickly / Expres'),
        ],
        string='Transportadora Jetby',
        default='',
        copy=False,
    )
    jetby_delivery_mode = fields.Selection(
        selection=[
            ('domicilio', 'Entrega a Domicilio'),
            ('agencia', 'Retiro en Agencia'),
        ],
        string='Modalidad de Entrega',
        default='domicilio',
        copy=False,
    )
    jetby_agency_id = fields.Many2one(
        'jetby.agency',
        string='Agencia de Retiro',
        copy=False,
    )
    jetby_pedido_id = fields.Integer(string='Jetby Pedido ID', copy=False, readonly=True)
    jetby_guia_id = fields.Integer(string='Jetby Guia ID', copy=False, readonly=True)
    jetby_estado = fields.Char(string='Jetby Status', copy=False, readonly=True)
    jetby_last_sync = fields.Datetime(string='Jetby Last Sync', copy=False, readonly=True)
    jetby_validation_ok = fields.Boolean(string='Validado para Jetby', copy=False, readonly=True)
    jetby_validation_msg = fields.Char(string='Resultado Validación Jetby', copy=False, readonly=True)
    jetby_cod_enabled = fields.Boolean(
        string='Pago Contra Entrega (COD)',
        copy=False,
        help='Si está activo, el courier cobrará al entregar.',
    )
    jetby_charge_shipping_only = fields.Boolean(
        string='Cliente paga solo el envío',
        copy=False,
        help='Si está activo, el courier cobrará únicamente el valor del flete al entregar.',
    )

    @api.onchange('jetby_charge_shipping_only')
    def _onchange_jetby_charge_shipping_only(self):
        for rec in self:
            if rec.jetby_charge_shipping_only:
                rec.jetby_cod_enabled = True

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('jetby_default_carrier') and not res.get('carrier_id'):
            carrier = self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1)
            if carrier:
                res['carrier_id'] = carrier.id
                res['jetby_cod_enabled'] = carrier.jetby_cod_enabled
        return res

    def action_jetby_choose_carrier(self):
        self.ensure_one()
        carrier = self.carrier_id
        if not carrier or carrier.delivery_type != 'jetby':
            raise UserError(_('Selecciona primero el método de envío Jetby.'))
        destino = (self.partner_id.city or '').strip()
        if not destino:
            raise UserError(_('El destinatario debe tener Ciudad configurada para cotizar transportadoras.'))
        warehouse = self.picking_type_id.warehouse_id
        origen, _bid, _w = carrier._jetby_resolve_origin(warehouse, self.company_id)
        peso_kg, _ww = carrier._jetby_compute_picking_weight(self)
        sale_order = self.sale_id
        valor_mercancia = sale_order.amount_total if sale_order else (sum(
            float(m.product_id.lst_price or 0.0) * max(float(m.product_uom_qty or 0.0), 0.0)
            for m in self.move_ids if m.product_id and m.product_id.type != 'service'
        ) or 10.0)
        con_cod = bool(self.jetby_cod_enabled or (sale_order and sale_order.jetby_cod_enabled) or self.jetby_charge_shipping_only or carrier.jetby_cod_enabled)
        return carrier._jetby_open_carrier_select_wizard(
            origen=origen,
            destino=destino,
            peso_kg=peso_kg,
            valor_mercancia=valor_mercancia,
            con_cod=con_cod,
            picking=self,
        )

    def action_jetby_load_agencies(self):
        self.ensure_one()
        carrier = self.carrier_id
        if not carrier or carrier.delivery_type != 'jetby':
            raise UserError(_('Selecciona primero el método de envío Jetby.'))
        city = (self.partner_id.city or '').strip()
        if not city:
            raise UserError(_('El destinatario debe tener Ciudad configurada para buscar agencias.'))
        carrier_filter = self.jetby_carrier_code or carrier.jetby_carrier_code or ''
        count = carrier._jetby_sync_agencies_for_city(city, carrier_filter)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Agencias Cargadas'),
                'message': _('Se cargaron %s agencia(s) en %s.', count, city),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_jetby_generate_shipment(self):
        for picking in self:
            carrier = picking.carrier_id
            if not carrier or carrier.delivery_type != 'jetby':
                raise UserError(_('Este albarán no tiene seleccionado el método de envío Jetby.'))
            if picking.state != 'done':
                raise UserError(_('Primero debes Validar el albarán antes de generar la guía en Jetby.'))
            if picking.jetby_guia_id and picking.carrier_tracking_ref:
                raise UserError(_('Este albarán ya tiene la guía %s generada.', picking.carrier_tracking_ref))
            carrier._jetby_generate_guide_for_picking(picking)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Guía Jetby Generada'),
                'message': _('Guía creada y etiqueta PDF adjuntada correctamente.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_jetby_print_label(self):
        self.ensure_one()
        carrier = self.carrier_id
        if not carrier or carrier.delivery_type != 'jetby':
            raise UserError(_('Este albarán no usa Jetby.'))
        ship_id = self.jetby_guia_id or self.jetby_pedido_id
        if not ship_id:
            raise UserError(_('Primero genera la guía de Jetby.'))
        att = self._jetby_attach_label(carrier, ship_id, self.carrier_tracking_ref)
        if not att:
            raise UserError(_('La etiqueta PDF aún no está disponible en Jetby. Intenta sincronizar en unos segundos.'))
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{att.id}?download=true',
            'target': 'new',
        }

    def _jetby_attach_label(self, carrier, shipment_id, guia_numero):
        self.ensure_one()
        filename = f'jetby_label_{guia_numero or shipment_id}.pdf'
        existing = self.env['ir.attachment'].search([
            ('res_model', '=', 'stock.picking'),
            ('res_id', '=', self.id),
            ('name', '=', filename),
        ], limit=1)
        if existing:
            return existing
        try:
            pdf_bytes = carrier._jetby_request('GET', f'shipments/{shipment_id}/label', raw=True)
            if pdf_bytes:
                attachment = self.env['ir.attachment'].create({
                    'name': filename,
                    'type': 'binary',
                    'datas': base64.b64encode(pdf_bytes),
                    'res_model': 'stock.picking',
                    'res_id': self.id,
                    'mimetype': 'application/pdf',
                })
                self.message_post(
                    body=_('Etiqueta PDF Jetby adjuntada (%s).', filename),
                    attachment_ids=[attachment.id],
                )
                return attachment
        except UserError as exc:
            _logger.info('Jetby label not ready yet for picking %s: %s', self.name, exc)
        return False

    def action_jetby_sync_status(self):
        for picking in self:
            carrier = picking.carrier_id
            if not carrier or carrier.delivery_type != 'jetby':
                continue
            if not picking.jetby_guia_id and picking.jetby_pedido_id:
                pending = carrier._jetby_request('GET', f'shipments/pending/{picking.jetby_pedido_id}')
                guia_id = pending.get('guia_id')
                guia_num = pending.get('guia_numero')
                vals = {
                    'jetby_estado': pending.get('estado') or picking.jetby_estado,
                    'jetby_last_sync': fields.Datetime.now(),
                }
                if guia_id:
                    vals['jetby_guia_id'] = int(guia_id)
                if guia_num:
                    vals['carrier_tracking_ref'] = guia_num
                picking.write(vals)
                if guia_id:
                    picking._jetby_attach_label(carrier, guia_id, guia_num)

            if picking.jetby_guia_id:
                status_data = carrier._jetby_request('GET', f'shipments/{picking.jetby_guia_id}/status')
                new_status = status_data.get('estado_jetby') or status_data.get('estado')
                picking.write({
                    'jetby_estado': new_status,
                    'jetby_last_sync': fields.Datetime.now(),
                })
                picking._jetby_attach_label(carrier, picking.jetby_guia_id, picking.carrier_tracking_ref)

    @api.model
    def _cron_jetby_sync_shipments(self):
        pickings = self.search([
            ('carrier_id.delivery_type', '=', 'jetby'),
            ('jetby_estado', 'not in', ['Entregado', 'Cancelado', 'Anulado']),
            '|', ('jetby_guia_id', '!=', False), ('jetby_pedido_id', '!=', False),
        ], limit=50)
        for picking in pickings:
            try:
                picking.action_jetby_sync_status()
            except Exception as exc:
                _logger.warning('Jetby cron sync failed for picking %s: %s', picking.name, exc)
