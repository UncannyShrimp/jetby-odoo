import base64
import logging
from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    jetby_pedido_id = fields.Integer(string='Jetby Pedido ID', copy=False, readonly=True)
    jetby_guia_id = fields.Integer(string='Jetby Guia ID', copy=False, readonly=True)
    jetby_estado = fields.Char(string='Jetby Status', copy=False, readonly=True)
    jetby_last_sync = fields.Datetime(string='Jetby Last Sync', copy=False, readonly=True)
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

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)
        for picking in pickings:
            if picking.sale_id:
                picking.write({
                    'jetby_cod_enabled': picking.sale_id.jetby_cod_enabled,
                    'jetby_charge_shipping_only': picking.sale_id.jetby_charge_shipping_only,
                })
        return pickings

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('jetby_default_carrier') and not res.get('carrier_id'):
            carrier = self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1)
            if carrier:
                res['carrier_id'] = carrier.id
        return res

    def _jetby_attach_label(self, carrier, shipment_id, guia_numero):
        self.ensure_one()
        try:
            pdf_bytes = carrier._jetby_request('GET', f'shipments/{shipment_id}/label', raw=True)
            if pdf_bytes:
                filename = f'jetby_label_{guia_numero or shipment_id}.pdf'
                existing = self.env['ir.attachment'].search([
                    ('res_model', '=', 'stock.picking'),
                    ('res_id', '=', self.id),
                    ('name', '=', filename),
                ], limit=1)
                if not existing:
                    attachment = self.env['ir.attachment'].create({
                        'name': filename,
                        'type': 'binary',
                        'datas': base64.b64encode(pdf_bytes),
                        'res_model': 'stock.picking',
                        'res_id': self.id,
                        'mimetype': 'application/pdf',
                    })
                    self.message_post(
                        body=_('Jetby shipping label attached (%s).', filename),
                        attachment_ids=[attachment.id],
                    )
        except UserError as exc:
            _logger.info('Jetby label not ready yet for picking %s: %s', self.name, exc)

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
