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
    'name': "Cyllo Shopify Connector",
    'summary': """Shopify Cyllo Connector enables users to connect with  
     shopify to cyllo and sync sale orders, customers and  products""",
    'description': """ Shopify Cyllo Connector enables users to connect with 
     shopify to cyllo and sync sale orders, customers and products.It also helps
     to synchronize creation, update and deletion of products, orders and 
     customers using webhooks.""",
    'version': "1.0",
    'author': "Cyllo",
    'company': "Cyllo",
    'maintainer': "Cyllo",
    'website': "https://www.cyllo.com",
    'category': 'Services',
    'depends': ['sale_management', 'stock', 'mail', 'base_setup'],
    'post_init_hook': 'post_init_hook',
    'external_dependencies': {
        'python': ['phonenumbers']
    },
    'data' : [
        'security/ir.model.access.csv',
        'views/shopify_configuration_views.xml',
        'views/shopify_location_views.xml',
        'wizard/shopify_token_wizard_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/shopify_operation_wizard_views.xml',
        'views/shopify_sync_views.xml',
        'views/shopify_queue_views.xml',
        'views/log_message_views.xml',
        'views/shopify_menus.xml',
    ],

    'license': 'LGPL-3',
    'installable': True,
    'application': True,
    'auto_install': False
}