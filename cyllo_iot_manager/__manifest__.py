# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cyllo(<https://www.cyllo.com>)
#    Author: Cyllo(<https://www.cyllo.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
{
    'name': 'Cyllo IoT Box',
    'category': 'Internet of Things',
    'summary': 'Integrated the IoT module with POS and Manufacturing workflows.',
    'description': """Connected the IoT module to the POS Customer Screen, Kitchen Display, and Shop Floor. Configured and tested the communication between IoT devices and Odoo to ensure real-time data synchronization and proper display of orders and work orders across all connected screens. Verified the functionality and resolved integration issues to ensure smooth operation.
""",
    'version': "1.0",
    'author': "Cyllo",
    'company': "Cyllo",
    'maintainer': "Cyllo",
    'website': "https://www.cyllo.com",
    'depends': ['base', 'web', 'barcodes', 'point_of_sale', 'bus', 'account', 'mrp', 'stock', 'cyllo_pos_kitchen_screen'],
    'icon': '/cyllo_iot_manager/static/description/cyllo_iot_manager.svg',
    'data': [
        'security/iot_security.xml',
        'security/ir.model.access.csv',
        'wizard/iot_box_connect_views.xml',
        'wizard/iot_print_invoice_views.xml',
        'views/iot_box_views.xml',
        'views/iot_device_views.xml',
        'views/iot_driver_views.xml',
        'views/iot_mrp_views.xml',
        'views/iot_menu.xml',
        'data/iot_data.xml',
    ],
    'assets': {
        # Backend: runs on EVERY Cyllo page — scanner + scale for all modules
        'web.assets_backend': [
            'cyllo_iot_manager/static/src/css/iot.css',
            'cyllo_iot_manager/static/src/js/iot_service.js',
            'cyllo_iot_manager/static/src/js/iot_box_list.js',
            'cyllo_iot_manager/static/src/xml/iot_box_list.xml',
        ],
        # POS: display updates + cash drawer
        'point_of_sale._assets_pos': [
            'cyllo_iot_manager/static/src/js/pos_iot.js',
        ],
    },
    'external_dependencies': {
        'python': ['paramiko']},
    'license': 'LGPL-3',
    'installable': True,
    'auto_install': False,
    'application': True,
}
