# -*- coding: utf-8 -*-

import logging

from odoo.modules.neutralize import neutralize_database
from .config import database_matches, get_bool, mode
from odoo.tools.misc import str2bool

from . import controllers
from . import models

_logger = logging.getLogger(__name__)


def apply_odoo_devtools_neutralization(env):
    """
    Reuse Odoo neutralization to disable background/external integrations
    for local debug databases. The neutralization is intentionally applied once
    because Odoo's SQL scripts are not fully idempotent.
    """
    if mode() != "local" or not database_matches(env) or not get_bool("odoo_devtools_neutralize"):
        return False

    ir_config = env["ir.config_parameter"].sudo()
    marker = "odoo_devtools.disabled_cron_ids"
    if ir_config.get_param(marker):
        return False
    env.cr.execute("SELECT id FROM ir_cron WHERE active ORDER BY id FOR UPDATE")
    active_ids = [row[0] for row in env.cr.fetchall()]
    database_is_neutralized = str2bool(
        str(ir_config.get_param("database.is_neutralized", default=False)),
        False,
    )

    if not database_is_neutralized:
        neutralize_database(env.cr)
        _logger.info("Odoo DevTools neutralization applied through Odoo core neutralize.")
    else:
        _logger.info("Core neutralization already present, applying local debug hardening only.")
    env.cr.execute("UPDATE ir_cron SET active = false WHERE active")
    ir_config.set_param(marker, str(active_ids))
    _logger.info("Odoo DevTools disabled scheduled actions: %s", active_ids)
    return True


def post_init_hook(env):
    apply_odoo_devtools_neutralization(env)
