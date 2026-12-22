from odoo import api, models
from odoo.tools import config


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        if config.get("odoo_devtools_mode", "local") == "local":
            return visible
        hidden = set()
        for name in ("menu_odoo_devtools_root", "menu_odoo_devtools_sql_console"):
            menu = self.env.ref(f"odoo_devtools.{name}", raise_if_not_found=False)
            if menu:
                hidden.add(menu.id)
        return visible - hidden
