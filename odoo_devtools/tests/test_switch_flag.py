# -*- coding: utf-8 -*-
from unittest.mock import patch

from lxml import html

from odoo.exceptions import AccessError, UserError
from odoo.addons.odoo_devtools import apply_odoo_devtools_neutralization
from odoo.addons.odoo_devtools.models.debug_login_service import OdooDevToolsService
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import config

TOOLS_ON_SWITCH_OFF = {
    "odoo_devtools": "True",
    "odoo_devtools_switch": "False",
    "odoo_devtools_auto": "True",
}
TOOLS_ON_SWITCH_DEFAULT = {
    "odoo_devtools": "True",
}


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSwitchFlag(TransactionCase):
    def setUp(self):
        super().setUp()
        self.startPatcher(patch.object(OdooDevToolsService, "is_local_request", return_value=True))
        self.startPatcher(patch.dict(config.options, {"odoo_devtools_database": self.env.cr.dbname}))

    def test_staging_hud_only(self):
        options = dict(odoo_devtools="True", odoo_devtools_mode="staging", proxy_mode=True,
                       odoo_devtools_switch="True", odoo_devtools_neutralize="True")
        with patch.dict(config.options, options):
            admin = self.env.ref("base.user_admin")
            service = self._service().with_user(admin)
            self.assertTrue(service._get_session_payload()["enabled"])
            self.assertFalse(service.is_switch_available())
            visible = self.env["ir.ui.menu"].with_user(admin)._visible_menu_ids()
            self.assertNotIn(self.env.ref("odoo_devtools.menu_odoo_devtools_sql_console").id, visible)
            self.assertFalse(service.with_user(self.env.ref("base.public_user"))._get_session_payload()["enabled"])
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))
            with self.assertRaises(AccessError):
                self.env["odoo_devtools.sql_console.rpc"].with_user(admin).execute_query("SELECT 1")

    def test_database_must_match(self):
        with patch.dict(config.options, {"odoo_devtools": "True", "odoo_devtools_database": ""}):
            self.assertFalse(self._service().is_available())
            self.assertEqual(self._service()._get_session_payload(), {"enabled": False})

    def test_switch_rejects_superuser(self):
        self.assertFalse(self._service()._get_switchable_user(1))

    def test_neutralize_opt_in_once(self):
        with patch.dict(config.options, {"odoo_devtools_neutralize": "False"}):
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))
        self.env["ir.config_parameter"].set_param("database.is_neutralized", "True")
        with patch.dict(config.options, {"odoo_devtools_neutralize": "True"}):
            self.assertTrue(apply_odoo_devtools_neutralization(self.env))
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))

    def _service(self):
        return self.env["odoo.devtools.login.service"].sudo()

    def test_switch_off_keeps_tools_but_blocks_login_features(self):
        with patch.dict(config.options, TOOLS_ON_SWITCH_OFF):
            service = self._service()
            self.assertTrue(service.is_available())
            self.assertFalse(service.is_switch_available())
            self.assertFalse(service.is_auto_login_enabled())
            payload = service._get_payload()
            self.assertTrue(payload["enabled"])
            self.assertFalse(payload["switch_enabled"])
            self.assertEqual(payload["internal_users"], [])
            self.assertEqual(payload["portal_users"], [])
            self.assertFalse(service._get_session_payload()["switch_enabled"])

    def test_switch_defaults_off_for_local_machines(self):
        # config.options is a ChainMap: odoo.conf values stay in a lower layer, so mask the
        # key with "" (read as unset) instead of deleting it.
        with patch.dict(config.options, {**TOOLS_ON_SWITCH_DEFAULT, "odoo_devtools_switch": ""}):
            service = self._service()
            self.assertFalse(service.is_switch_available())
            self.assertFalse(service._get_payload()["internal_users"])


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSqlConsoleAccess(TransactionCase):
    def test_sql_console_admin_only(self):
        user = new_test_user(self.env, login="ld_plain_user", groups="base.group_user")
        rpc = self.env["odoo_devtools.sql_console.rpc"]
        options = dict(TOOLS_ON_SWITCH_OFF, odoo_devtools_database=self.env.cr.dbname,
                       odoo_devtools_allow_db_update="False")
        with patch.dict(config.options, options), patch.object(OdooDevToolsService, "is_local_request", return_value=True):
            with self.assertRaises(AccessError):
                rpc.with_user(user).execute_query("SELECT 1")
            result = rpc.with_user(self.env.ref("base.user_admin")).execute_query("SELECT 1")
            self.assertEqual(result["rows"], [[1]])
            admin = rpc.with_user(self.env.ref("base.user_admin"))
            settings = admin.execute_query(
                "SELECT current_setting('transaction_read_only'), current_setting('statement_timeout')"
            )
            self.assertEqual(settings["rows"], [["on", "5s"]])
            self.assertEqual(len(admin.execute_query("SELECT generate_series(1, 501)", 0)["rows"]), 500)
            with self.assertRaises(UserError):
                admin.execute_query("SELECT 1; SELECT 2")

    def test_sql_console_off_when_odoo_devtools_off(self):
        with patch.dict(config.options, {"odoo_devtools": "False"}):
            with self.assertRaises(AccessError):
                self.env["odoo_devtools.sql_console.rpc"].with_user(
                    self.env.ref("base.user_admin")
                ).execute_query("SELECT 1")


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSwitchRoute(HttpCase):
    def test_login_switch_post(self):
        options = dict(odoo_devtools="True", odoo_devtools_database=self.env.cr.dbname,
                       odoo_devtools_switch="True", odoo_devtools_auto="False")
        with patch.dict(config.options, options):
            page = self.url_open("/web/login")
            token = html.fromstring(page.content).xpath(
                '//form[@action="/odoo_devtools/switch"]/input[@name="csrf_token"]/@value'
            )[0]
            path = "/odoo_devtools/switch"
            data = {"csrf_token": token, "user_id": "1"}
            self.assertEqual(self.url_open(path, data=data, allow_redirects=False).status_code, 404)
            data["user_id"] = "2"
            proxy = self.url_open(path, data=data, headers={"X-Forwarded-For": "127.0.0.1"}, allow_redirects=False)
            self.assertEqual(proxy.status_code, 404)
            self.assertIn(self.url_open(path, data=data, allow_redirects=False).status_code, (302, 303))

    def test_staging_admin_http(self):
        options = dict(odoo_devtools="True", odoo_devtools_mode="staging",
                       odoo_devtools_database=self.env.cr.dbname, proxy_mode=True)
        with patch.dict(config.options, options):
            self.authenticate("admin", "admin")
            response = self.url_open("/odoo_devtools/payload",
                                     json={"jsonrpc": "2.0", "method": "call", "params": {}, "id": 1})
            self.assertIn("X-Odoo-SQL-Queries", response.headers)
            payload = response.json()["result"]
            self.assertTrue(payload["enabled"])
            self.assertFalse(payload["switch_enabled"])
            self.assertNotIn("boot_pid", payload)

    def test_debug_disabled(self):
        with patch.dict(config.options, {"odoo_devtools": "False"}):
            response = self.url_open("/web/login")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("X-Odoo-SQL-Queries", response.headers)
            self.assertNotIn("X-Odoo-DevTools-Runtime-Token", response.headers)

    def test_switch_off(self):
        with patch.dict(config.options, TOOLS_ON_SWITCH_OFF):
            res = self.url_open("/odoo_devtools/switch?user_id=2", allow_redirects=False)
            self.assertIn(res.status_code, (404, 405))
            res = self.url_open("/web/login", allow_redirects=False)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("/odoo_devtools/switch", res.text)
            self.assertNotIn("X-Odoo-SQL-Queries", res.headers)
            self.assertNotIn("X-Odoo-DevTools-Runtime-Token", res.headers)
