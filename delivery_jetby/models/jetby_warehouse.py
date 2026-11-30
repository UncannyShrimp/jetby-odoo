from odoo import api, fields, models


class JetbyWarehouse(models.Model):
    _name = 'jetby.warehouse'
    _description = 'Jetby Warehouse'
    _order = 'name'

    jetby_id = fields.Integer(string='Jetby ID', required=True, index=True)
    name = fields.Char(string='Warehouse Name', required=True)
    address = fields.Char(string='Address')
    reference = fields.Char(string='Reference')
    geo_id = fields.Integer(string='Geo ID')
    contact_name = fields.Char(string='Contact Name')
    contact_phone = fields.Char(string='Contact Phone')

    @api.depends('name', 'address')
    def _compute_display_name(self):
        for rec in self:
            if rec.address:
                rec.display_name = f'{rec.name} — {rec.address}'
            else:
                rec.display_name = rec.name or f'Bodega #{rec.jetby_id}'
