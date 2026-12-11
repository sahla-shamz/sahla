# -*- coding: utf-8 -*-
{
    'name': 'Cyllo App Store (Client)',
    'version': '17.0.2.0.0',
    'category': 'Technical',
    'summary': 'Browse and install verified apps from apps.cyllo.com, on Cyllo '
               'Cloud and on self-hosted servers',
    'author': 'Cyllo',
    'company': 'Cyllo',
    'maintainer': 'Cyllo',
    'website': 'https://www.cyllo.com',
    'depends': ['base', 'auth_oauth'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_config_parameter_data.xml',
        'data/ir_cron_data.xml',
        'views/cyllo_store_app_views.xml',
        'views/store_log_views.xml',
        'views/auth_signup_login_templates.xml',
        'views/login_templates.xml',
        'wizard/install_wizard_views.xml',
        'wizard/manual_result_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'cyllo_store_client/static/src/js/search_panel_patch.js',
            'cyllo_store_client/static/src/scss/cyllo_store.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'license': 'LGPL-3',
    'installable': True,
    'auto_install': False,
    'application': False,
}
