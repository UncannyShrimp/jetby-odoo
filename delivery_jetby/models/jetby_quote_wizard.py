from odoo import _, api, fields, models
from odoo.exceptions import UserError


class JetbyQuoteWizard(models.TransientModel):
    _name = 'jetby.quote.wizard'
    _description = 'Jetby Quick Shipping Quote Wizard'

    carrier_id = fields.Many2one(
        'delivery.carrier',
        string='Método Jetby',
        required=True,
        domain=[('delivery_type', '=', 'jetby')],
        default=lambda self: self.env['delivery.carrier'].search([('delivery_type', '=', 'jetby')], limit=1),
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Almacén de Origen',
        default=lambda self: self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1),
    )
    origin_city = fields.Char(string='Ciudad de Origen', required=True, default='Quito')
    origin_address = fields.Char(string='Dirección de Origen (Opcional)')
    destination_city = fields.Char(string='Ciudad de Destino', required=True, default='Guayaquil')
    destination_address = fields.Char(string='Dirección de Entrega (Opcional)')
    weight_kg = fields.Float(string='Peso (kg)', required=True, default=1.0)
    declared_value = fields.Float(string='Valor Declarado ($)', default=25.0)
    cod_enabled = fields.Boolean(string='Pago Contra Entrega (COD)', default=False)
    coverage_check_label = fields.Char(string='Verificación de Localidades', readonly=True)
    line_ids = fields.One2many('jetby.quote.line.wizard', 'wizard_id', string='Transportadoras Disponibles', readonly=True)

    @api.onchange('warehouse_id')
    def _onchange_warehouse_id(self):
        for rec in self:
            if rec.warehouse_id and rec.warehouse_id.partner_id:
                if rec.warehouse_id.partner_id.city:
                    rec.origin_city = rec.warehouse_id.partner_id.city
                if rec.warehouse_id.partner_id.street:
                    rec.origin_address = rec.warehouse_id.partner_id.street

    def _lookup_city_label(self, city_name, address=None, role_label='Ciudad'):
        if address and address.strip():
            res = self.carrier_id._jetby_verify_address(address, city_name, role_label=role_label)
            return f'✓ {res.get("direccion_formateada")} (ID {res.get("geo_id")})'
        data = self.carrier_id._jetby_request('GET', 'locations/search', params={'q': city_name.strip(), 'limit': 1})
        results = data if isinstance(data, list) else data.get('localidades') or data.get('results') or data.get('data') or []
        if not results:
            raise UserError(_('Jetby no encontró la ciudad "%s". Verifica el nombre del cantón o ciudad.', city_name))
        best = results[0]
        geo_id = best.get('geo_id') or best.get('id')
        display = best.get('display_name') or best.get('nombre') or city_name
        return f'✓ {display} (ID {geo_id})'

    def action_quote(self):
        self.ensure_one()
        if not self.carrier_id:
            raise UserError(_('Configura primero un método de envío Jetby.'))

        orig_label = self._lookup_city_label(self.origin_city, self.origin_address, role_label='Dirección de Origen')
        dest_label = self._lookup_city_label(self.destination_city, self.destination_address, role_label='Dirección de Entrega')
        self.coverage_check_label = f'{orig_label}  →  {dest_label}'

        payload = {
            'origen_nombre': self.origin_city.strip(),
            'destino_nombre': self.destination_city.strip(),
            'peso_kg': max(float(self.weight_kg or 1.0), 0.1),
            'con_cod': bool(self.cod_enabled),
            'valor_mercancia': float(self.declared_value or 0.0),
        }
        data = self.carrier_id._jetby_request('POST', 'quote', payload=payload)
        self.line_ids.unlink()
        lines = []
        for q in data.get('cotizaciones') or []:
            desglose = q.get('desglose') or {}
            lines.append((0, 0, {
                'carrier_codigo': q.get('carrier_codigo', ''),
                'carrier_nombre': q.get('carrier_nombre', ''),
                'con_cobertura': bool(q.get('con_cobertura', True)),
                'tipo_trayecto': q.get('tipo_trayecto') or '',
                'flete': float(desglose.get('flete', 0.0)),
                'seguro': float(desglose.get('seguro', 0.0)),
                'cod_fee': float(desglose.get('cod', 0.0)),
                'total': float(desglose.get('total', 0.0)),
            }))
        self.line_ids = lines
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'jetby.quote.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class JetbyQuoteLineWizard(models.TransientModel):
    _name = 'jetby.quote.line.wizard'
    _description = 'Jetby Quote Result Line'

    wizard_id = fields.Many2one('jetby.quote.wizard', ondelete='cascade')
    carrier_codigo = fields.Char(string='Code')
    carrier_nombre = fields.Char(string='Carrier')
    con_cobertura = fields.Boolean(string='Coverage')
    tipo_trayecto = fields.Char(string='Route Type')
    flete = fields.Float(string='Freight ($)')
    seguro = fields.Float(string='Insurance ($)')
    cod_fee = fields.Float(string='COD Fee ($)')
    total = fields.Float(string='Total ($)')
