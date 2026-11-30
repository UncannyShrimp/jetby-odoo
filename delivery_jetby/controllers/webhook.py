import hashlib
import hmac
import json
import logging
from odoo import fields, http
from odoo.http import request

_logger = logging.getLogger(__name__)


class JetbyWebhookController(http.Controller):

    @http.route('/jetby/webhook', type='http', auth='public', methods=['POST'], csrf=False)
    def jetby_webhook(self):
        raw_body = request.httprequest.get_data()
        signature = request.httprequest.headers.get('X-Jetby-Signature', '')

        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except Exception:
            return request.make_json_response({'error': 'Invalid JSON'}, status=400)

        # Verify HMAC if any Jetby carrier has a webhook secret configured
        carriers = request.env['delivery.carrier'].sudo().search([
            ('delivery_type', '=', 'jetby'),
            ('jetby_webhook_secret', '!=', False),
        ])
        if carriers:
            valid = False
            for carrier in carriers:
                expected = 'sha256=' + hmac.new(
                    carrier.jetby_webhook_secret.encode('utf-8'),
                    raw_body,
                    hashlib.sha256,
                ).hexdigest()
                if hmac.compare_digest(expected, signature):
                    valid = True
                    break
            if not valid:
                _logger.warning('Jetby webhook signature mismatch')
                return request.make_json_response({'error': 'Invalid signature'}, status=401)

        data = payload.get('data') or {}
        guia_numero = data.get('guia_numero')
        estado_nuevo = data.get('estado_nuevo') or payload.get('evento')

        if guia_numero:
            pickings = request.env['stock.picking'].sudo().search([
                ('carrier_tracking_ref', '=', guia_numero),
            ])
            for picking in pickings:
                picking.write({
                    'jetby_estado': estado_nuevo,
                    'jetby_last_sync': fields.Datetime.now(),
                })
                picking.message_post(
                    body=f"Jetby Webhook ({payload.get('evento')}): {estado_nuevo}"
                )

        return request.make_json_response({'ok': True})
