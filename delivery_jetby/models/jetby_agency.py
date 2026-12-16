from odoo import api, fields, models


class JetbyAgency(models.Model):
    _name = 'jetby.agency'
    _description = 'Jetby Pickup/Delivery Agency'
    _order = 'carrier_code, city, name'

    jetby_id = fields.Integer(string='Agency ID', required=True, index=True)
    carrier_code = fields.Char(string='Carrier', required=True, index=True)
    name = fields.Char(string='Agency Name', required=True)
    city = fields.Char(string='City', index=True)
    address = fields.Char(string='Address')
    schedule = fields.Char(string='Schedule')
    phone = fields.Char(string='Phone')
    supports_cod = fields.Boolean(string='Supports COD', default=False)

    @api.depends('name', 'address', 'carrier_code')
    def _compute_display_name(self):
        for rec in self:
            prefix = f'[{rec.carrier_code.upper()}] ' if rec.carrier_code else ''
            addr = f' — {rec.address}' if rec.address else ''
            rec.display_name = f'{prefix}{rec.name}{addr}'
