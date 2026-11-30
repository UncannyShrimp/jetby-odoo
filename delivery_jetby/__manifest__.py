{
    'name': 'Jetby Shipping',
    'version': '19.0.1.9.0',
    'category': 'Shipping',
    'summary': 'Multi-carrier shipping, rate quotes, labels and tracking via Jetby',
    'description': """
        Integrate Odoo with Jetby (https://jetby.app) to:
        - Quote shipping rates across multiple Ecuadorian carriers (Servientrega, Laar, Gintracom, Tramaco, etc.)
        - Create shipments automatically when validating delivery orders (with COD support)
        - Download and attach shipping labels (PDF) directly to delivery orders
        - Receive real-time tracking updates via webhooks and scheduled sync
    """,
    'author': 'Jetby',
    'website': 'https://jetby.app',
    'support': 'soporte@jetby.app',
    'license': 'LGPL-3',
    'images': ['static/description/icon.png'],
    'depends': ['delivery', 'stock_delivery', 'sale'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron.xml',
        'views/delivery_carrier_views.xml',
        'views/product_template_views.xml',
        'views/sale_order_views.xml',
        'views/stock_picking_views.xml',
        'views/stock_warehouse_views.xml',
        'views/jetby_quote_wizard_views.xml',
        'views/jetby_menus.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
