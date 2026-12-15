import math
from odoo import _, fields, models
from odoo.exceptions import UserError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    jetby_product_id = fields.Integer(string='Jetby Product ID', copy=False, readonly=True)
    jetby_synced = fields.Boolean(string='Sincronizado en Jetby', copy=False, readonly=True)
    jetby_last_sync = fields.Datetime(string='Última Sync Jetby', copy=False, readonly=True)
    jetby_sync_status = fields.Char(string='Estado Sync Jetby', copy=False, readonly=True)

    def action_jetby_sync_products(self):
        carrier = self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1)
        if not carrier:
            raise UserError(_('Configura primero un método de envío Jetby en Jetby > Configuración.'))

        synced = 0
        for prod in self:
            if prod.type == 'service':
                continue
            peso_kg = carrier._jetby_weight_to_kg(prod.weight)
            if peso_kg <= 0:
                raise UserError(_(
                    'El producto "%s" tiene Peso = 0. Actualiza el Peso (> 0) en la pestaña Inventario antes de sincronizar con Jetby.',
                    prod.display_name,
                ))
            vol_m3 = float(prod.volume or 0.0)
            side_cm = round((vol_m3 * 1_000_000.0) ** (1.0 / 3.0), 2) if vol_m3 > 0 else 10.0
            side_cm = max(side_cm, 1.0)

            sku = (prod.default_code or f'ODOO-{prod.id}').strip()
            payload = {
                'sku': sku,
                'nombre': prod.name,
                'precio': float(prod.list_price or 0.0),
                'peso_kg': round(float(peso_kg), 3),
                'largo_cm': side_cm,
                'ancho_cm': side_cm,
                'alto_cm': side_cm,
            }
            try:
                resp = carrier._jetby_request('POST', 'products/sync', payload=payload)
                jetby_id = resp.get('producto_id') or resp.get('id') or 0
                accion = resp.get('accion') or 'sincronizado'
                prod.write({
                    'jetby_product_id': int(jetby_id) if jetby_id else prod.jetby_product_id,
                    'jetby_synced': True,
                    'jetby_last_sync': fields.Datetime.now(),
                    'jetby_sync_status': f'✓ {accion} (ID: {jetby_id})',
                })
                synced += 1
            except UserError as exc:
                prod.write({
                    'jetby_synced': False,
                    'jetby_last_sync': fields.Datetime.now(),
                    'jetby_sync_status': f'✗ {str(exc)[:120]}',
                })
                raise

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Sincronización Jetby Exitosa'),
                'message': _('%s producto(s) sincronizado(s) correctamente con Jetby.', synced),
                'type': 'success',
                'sticky': False,
            },
        }


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def action_jetby_sync_products(self):
        return self.mapped('product_tmpl_id').action_jetby_sync_products()
