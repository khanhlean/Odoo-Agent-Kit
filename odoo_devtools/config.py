"""Configuration shared by the install hook, HUD and console."""

from odoo.tools import config
from odoo.tools.misc import str2bool


def get_bool(*keys, default=False):
    for key in keys:
        value = config.get(key)
        if value not in (None, ""):
            return str2bool(str(value), default)
    return default


def mode():
    return config.get("odoo_devtools_mode", "local")


def database_matches(env):
    return env.cr.dbname == config.get("odoo_devtools_database")
