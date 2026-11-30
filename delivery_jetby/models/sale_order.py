from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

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

    @api.onchange('jetby_charge_shipping_only')
    def _onchange_jetby_charge_shipping_only(self):
        for rec in self:
            if rec.jetby_charge_shipping_only:
                rec.jetby_cod_enabled = True

    def action_confirm(self):
        res = super().action_confirm()
        for order in self:
            if order.picking_ids:
                order.picking_ids.write({
                    'jetby_cod_enabled': order.jetby_cod_enabled,
                    'jetby_charge_shipping_only': order.jetby_charge_shipping_only,
                })
        return res
