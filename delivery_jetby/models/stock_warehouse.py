from odoo import fields, models


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    jetby_warehouse_id = fields.Many2one(
        'jetby.warehouse',
        string='Bodega Jetby',
        help='Selecciona la bodega registrada en Jetby asociada a este almacén (usa "Sincronizar Bodegas" en Configuración Jetby si aún no aparece).',
    )
    jetby_bodega_id = fields.Integer(
        string='Jetby Bodega ID',
        related='jetby_warehouse_id.jetby_id',
        readonly=True,
    )
    jetby_origin_city = fields.Char(
        string='Ciudad de Origen (Almacén)',
        related='partner_id.city',
        readonly=True,
        help='Ciudad leída desde la dirección del contacto de este almacén.',
    )
