from odoo import _, fields, models
from odoo.exceptions import UserError


class JetbyCarrierSelectWizard(models.TransientModel):
    _name = 'jetby.carrier.select.wizard'
    _description = 'Jetby Select Carrier With Prices Wizard'

    sale_order_id = fields.Many2one('sale.order', string='Pedido')
    picking_id = fields.Many2one('stock.picking', string='Albarán')
    origin_city = fields.Char(string='Origen', readonly=True)
    destination_city = fields.Char(string='Destino', readonly=True)
    weight_kg = fields.Float(string='Peso (kg)', readonly=True)
    cod_enabled = fields.Boolean(string='COD', readonly=True)
    line_ids = fields.One2many('jetby.carrier.select.line', 'wizard_id', string='Opciones Disponibles')


class JetbyCarrierSelectLine(models.TransientModel):
    _name = 'jetby.carrier.select.line'
    _description = 'Jetby Carrier Option Line'

    wizard_id = fields.Many2one('jetby.carrier.select.wizard', ondelete='cascade')
    carrier_codigo = fields.Char(string='Código', readonly=True)
    carrier_nombre = fields.Char(string='Transportadora', readonly=True)
    tipo_trayecto = fields.Char(string='Trayecto', readonly=True)
    flete = fields.Float(string='Flete ($)', readonly=True)
    seguro = fields.Float(string='Seguro ($)', readonly=True)
    cod_fee = fields.Float(string='COD ($)', readonly=True)
    total = fields.Float(string='Total ($)', readonly=True)

    def action_select_carrier(self):
        self.ensure_one()
        wiz = self.wizard_id
        if wiz.sale_order_id:
            wiz.sale_order_id.write({'jetby_carrier_code': self.carrier_codigo})
        if wiz.picking_id:
            wiz.picking_id.write({'jetby_carrier_code': self.carrier_codigo})
        return {'type': 'ir.actions.act_window_close'}
