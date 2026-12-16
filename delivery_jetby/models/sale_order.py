from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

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
    jetby_cod_enabled = fields.Boolean(
        string='Pago Contra Entrega (COD)',
        copy=False,
        help='Si está activo, el courier cobrará el valor al entregar el paquete.',
    )
    jetby_charge_shipping_only = fields.Boolean(
        string='Cliente paga solo el envío',
        copy=False,
        help='Si está activo, el courier cobrará únicamente el valor del flete al entregar (útil cuando los productos ya fueron pagados).',
    )

    @api.onchange('carrier_id')
    def _onchange_jetby_carrier_id(self):
        for rec in self:
            if rec.carrier_id and rec.carrier_id.delivery_type == 'jetby':
                rec.jetby_cod_enabled = rec.carrier_id.jetby_cod_enabled
                if rec.carrier_id.jetby_carrier_code and not rec.jetby_carrier_code:
                    rec.jetby_carrier_code = rec.carrier_id.jetby_carrier_code

    @api.onchange('jetby_charge_shipping_only')
    def _onchange_jetby_charge_shipping_only(self):
        for rec in self:
            if rec.jetby_charge_shipping_only:
                rec.jetby_cod_enabled = True

    def action_jetby_choose_carrier(self):
        self.ensure_one()
        carrier = self.carrier_id if (self.carrier_id and self.carrier_id.delivery_type == 'jetby') else self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1)
        if not carrier:
            raise UserError(_('Configura primero un método de envío Jetby.'))
        destino = (self.partner_shipping_id.city or self.partner_id.city or '').strip()
        if not destino:
            raise UserError(_('El cliente debe tener una Ciudad configurada para cotizar transportadoras.'))
        origen, _bid, _w = carrier._jetby_resolve_origin(self.warehouse_id, self.company_id)
        peso_kg, _ww = carrier._jetby_compute_order_weight(self)
        con_cod = bool(self.jetby_cod_enabled or self.jetby_charge_shipping_only or carrier.jetby_cod_enabled)
        return carrier._jetby_open_carrier_select_wizard(
            origen=origen,
            destino=destino,
            peso_kg=peso_kg,
            valor_mercancia=self.amount_total,
            con_cod=con_cod,
            sale_order=self,
        )

    def action_jetby_load_agencies(self):
        self.ensure_one()
        carrier = self.carrier_id if (self.carrier_id and self.carrier_id.delivery_type == 'jetby') else self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1)
        if not carrier:
            raise UserError(_('Configura primero un método de envío Jetby.'))
        city = (self.partner_shipping_id.city or self.partner_id.city or '').strip()
        if not city:
            raise UserError(_('El cliente debe tener una Ciudad configurada para buscar agencias.'))
        carrier_filter = self.jetby_carrier_code or carrier.jetby_carrier_code or ''
        count = carrier._jetby_sync_agencies_for_city(city, carrier_filter)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Agencias Cargadas'),
                'message': _('Se cargaron %s agencia(s) en %s. Ya puedes elegirla en "Agencia de Retiro".', count, city),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_confirm(self):
        res = super().action_confirm()
        for order in self:
            if order.picking_ids:
                order.picking_ids.write({
                    'jetby_carrier_code': order.jetby_carrier_code,
                    'jetby_delivery_mode': order.jetby_delivery_mode,
                    'jetby_agency_id': order.jetby_agency_id.id if order.jetby_agency_id else False,
                    'jetby_cod_enabled': order.jetby_cod_enabled,
                    'jetby_charge_shipping_only': order.jetby_charge_shipping_only,
                })
        return res
