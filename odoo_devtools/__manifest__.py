# -*- coding: utf-8 -*-
{
    "name": "Odoo DevTools",
    "summary": "Development and staging tools for Odoo 19",
    "version": "19.0.3.0.0",
    "category": "Tools",
    "depends": ["web", "mail", "html_editor", "portal"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "views/support_views.xml",
        "views/sql_console_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "odoo_devtools/static/src/support_dialog.js",
            "odoo_devtools/static/src/menu.js",
            "odoo_devtools/static/src/utils/*.js",
            "odoo_devtools/static/src/sql_console/*.js",
            "odoo_devtools/static/src/sql_console/*.xml",
            "odoo_devtools/static/src/sql_console/*.scss",

            "odoo_devtools/static/src/core/debug/*.js",
            "odoo_devtools/static/src/core/debug/*.xml",

            "odoo_devtools/static/src/odoo_devtools_hud/*.xml",
            "odoo_devtools/static/src/odoo_devtools_hud/*.scss",

            "odoo_devtools/static/src/webclient/webclient_patch_actions.js",
            "odoo_devtools/static/src/webclient/webclient_patch_perf.js",
            "odoo_devtools/static/src/webclient/webclient_patch_runtime.js",
            "odoo_devtools/static/src/webclient/webclient_patch_view_info.js",
            "odoo_devtools/static/src/webclient/webclient_patch_chatter.js",
            "odoo_devtools/static/src/webclient/webclient_patch.js",

            "odoo_devtools/static/src/webclient/*.xml",

            "odoo_devtools/static/src/webclient/user_menu/*.js",

            "odoo_devtools/static/src/webclient/navbar/*.scss",
        ],
        'html_editor.assets_editor': [
            'odoo_devtools/static/src/main/position_plugin_patch.js',
            'odoo_devtools/static/src/main/editor_optimize.scss',
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
    "license": "AGPL-3",
    "author": "khanhlean",
}
