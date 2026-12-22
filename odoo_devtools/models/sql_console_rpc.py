# -*- coding: utf-8 -*-

import re
import time
from contextlib import closing

import psycopg2

from odoo import _, api, models
from odoo.exceptions import AccessError, UserError
from odoo.sql_db import connection_info_for
from ..config import get_bool


class OdooDevToolsSqlConsoleRpc(models.AbstractModel):
    _name = "odoo_devtools.sql_console.rpc"
    _description = "Odoo DevTools SQL Console RPC"

    @api.model
    def _serialize_value(self, value):
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        return str(value)

    @api.model
    def execute_query(self, query, limit=500):
        if not self.env["odoo.devtools.login.service"].sudo()._is_available():
            raise AccessError(_("SQL console is disabled (odoo_devtools is off)."))
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("SQL console is for administrators only."))

        query = (query or "").strip()
        if not query:
            raise UserError(_("SQL query is required."))

        allow_db_update = get_bool("odoo_devtools_allow_db_update")
        query = query.removesuffix(";").rstrip()
        if not query or ";" in query:
            raise UserError(_("Enter one statement without embedded semicolons."))

        try:
            limit = int(limit or 0)
        except (TypeError, ValueError):
            raise UserError(_("Limit must be an integer greater than or equal to 0."))

        if limit < 0:
            raise UserError(_("Limit must be greater than or equal to 0."))

        # Reject common side-effect functions early. PostgreSQL enforces transaction permissions.
        if not allow_db_update and (
            not re.match(r"(?i)^(select|with|values)\b", query)
            or re.search(r"(?i)\b(pg_terminate_backend|pg_cancel_backend|setval|nextval|set_config)\b", query)
        ):
            raise UserError(_("Use a read-only SELECT, WITH or VALUES query."))

        limit = min(limit or 500, 500)
        started_at = time.perf_counter()
        # Keep console transactions and session settings out of the ORM pool.
        _dbname, params = connection_info_for(self.env.cr.dbname)
        with closing(psycopg2.connect(**params)) as conn:
            conn.set_session(readonly=not allow_db_update)
            with conn.cursor() as setup:
                setup.execute("SET LOCAL statement_timeout = '5s'")
            # A named cursor streams SELECT results instead of buffering all rows.
            with conn.cursor(name=None if allow_db_update else "odoo_devtools") as cr:
                cr.execute(query)
                values = cr.fetchmany(limit) if cr.name or cr.description else []
                headers = [column[0] for column in cr.description or ()]
                rowcount = cr.rowcount
                rows = [[self._serialize_value(v) for v in row] for row in values]
            if allow_db_update:
                conn.commit()
            else:
                conn.rollback()
        duration_ms = int((time.perf_counter() - started_at) * 1000)

        return {
            "headers": headers,
            "rows": rows,
            "duration_ms": duration_ms,
            "rowcount": rowcount,
        }
