# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.addons.odoo_devtools import apply_odoo_devtools_neutralization
from odoo.addons.odoo_devtools.models.debug_login_service import OdooDevToolsService
from odoo.addons.odoo_devtools.query_trace import QueryTraceStore
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import config

LOCAL_SETTINGS = {
    "odoo_devtools": "True",
    "odoo_devtools_switch": "False",
    "odoo_devtools_mode": "local",
    "odoo_devtools_auto": "True",
}


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSwitchFlag(TransactionCase):
    def setUp(self):
        super().setUp()
        self.startPatcher(patch.object(OdooDevToolsService, "_is_local_request", return_value=True))
        self.startPatcher(patch.dict(config.options, {"odoo_devtools_database": self.env.cr.dbname, "odoo_devtools_mode": "local"}))

    def test_staging_hud_only(self):
        options = dict(odoo_devtools="True", odoo_devtools_mode="staging", proxy_mode=True,
                       odoo_devtools_switch="True", odoo_devtools_neutralize="True")
        with patch.dict(config.options, options):
            admin = self.env.ref("base.user_admin")
            service = self._service().with_user(admin)
            self.assertTrue(service._get_session_payload()["enabled"])
            self.assertFalse(service._is_available())
            visible = self.env["ir.ui.menu"].with_user(admin)._visible_menu_ids()
            self.assertNotIn(self.env.ref("odoo_devtools.menu_odoo_devtools_sql_console").id, visible)
            self.assertFalse(service.with_user(self.env.ref("base.public_user"))._get_session_payload()["enabled"])
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))
            with self.assertRaises(AccessError):
                self.env["odoo_devtools.sql_console.rpc"].with_user(admin).execute_query("SELECT 1")

    def test_trace_is_private_to_user_and_database(self):
        store = QueryTraceStore()
        summary = {"nplusone_count": 1}
        trace = store.put(summary, owner=("alpha", 2))
        self.assertEqual(store.get(trace, owner=("alpha", 2)), summary)
        self.assertEqual(store.get(trace, owner=("alpha", 3)), {})
        self.assertEqual(store.get(trace, owner=("beta", 2)), {})

    def test_database_must_match(self):
        with patch.dict(config.options, {"odoo_devtools": "True", "odoo_devtools_database": ""}):
            self.assertFalse(self._service()._is_available())
            self.assertEqual(self._service()._get_session_payload(), {"enabled": False})

    def test_neutralize_opt_in_once(self):
        with patch.dict(config.options, {"odoo_devtools_neutralize": "False"}):
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))
        self.env["ir.config_parameter"].set_param("database.is_neutralized", "True")
        with patch.dict(config.options, {"odoo_devtools_neutralize": "True"}):
            self.assertTrue(apply_odoo_devtools_neutralization(self.env))
            self.assertFalse(apply_odoo_devtools_neutralization(self.env))

    def _service(self):
        return self.env["odoo.devtools.login.service"].sudo()

    def test_local_hud_has_no_login_controls(self):
        with patch.dict(config.options, LOCAL_SETTINGS):
            payload = self._service()._get_session_payload()
            self.assertTrue(payload["enabled"])
            self.assertNotIn("default_uid", payload)
            self.assertNotIn("switch_enabled", payload)


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSqlConsoleAccess(TransactionCase):
    def test_sql_console_admin_only(self):
        user = new_test_user(self.env, login="ld_plain_user", groups="base.group_user")
        rpc = self.env["odoo_devtools.sql_console.rpc"]
        options = dict(LOCAL_SETTINGS, odoo_devtools_database=self.env.cr.dbname,
                       odoo_devtools_allow_db_update="False")
        with patch.dict(config.options, options), patch.object(OdooDevToolsService, "_is_local_request", return_value=True):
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
            for query in ("SELECT '--', 1; DELETE FROM res_partner WHERE false",
                          "SELECT '/*'; SELECT 2", "DO $a$ BEGIN END $a$",
                          "SELECT pg_terminate_backend(0)", "SELECT setval('example', 1)"):
                with self.subTest(query=query), self.assertRaises(UserError):
                    admin.execute_query(query)

    def test_sql_console_off_when_odoo_devtools_off(self):
        with patch.dict(config.options, {"odoo_devtools": "False"}):
            with self.assertRaises(AccessError):
                self.env["odoo_devtools.sql_console.rpc"].with_user(
                    self.env.ref("base.user_admin")
                ).execute_query("SELECT 1")


@tagged("post_install", "-at_install", "odoo_devtools")
class TestOdooDevToolsSwitchRoute(HttpCase):
    def test_legacy_passwordless_settings_are_inert(self):
        options = dict(odoo_devtools="True", odoo_devtools_database=self.env.cr.dbname,
                       odoo_devtools_switch="True", odoo_devtools_auto="True")
        with patch.dict(config.options, options):
            page = self.url_open("/web/login", allow_redirects=False)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("/odoo_devtools/switch", page.text)
            self.assertEqual(self.url_open("/odoo_devtools/switch", data={"user_id": 2}).status_code, 404)

    def test_portal_cannot_view_debug_data(self):
        portal = new_test_user(self.env, login="portal_check", password="portal_check", groups="base.group_portal")
        self.authenticate(portal.login, "portal_check")
        with patch.dict(config.options, dict(odoo_devtools="True", odoo_devtools_mode="staging",
                                             odoo_devtools_database=self.env.cr.dbname)):
            for route in ("view_info", "query_trace", "payload", "runtime"):
                response = self.url_open("/odoo_devtools/" + route, json={"jsonrpc": "2.0", "params": {}})
                self.assertTrue(response.status_code == 404 or response.json()["error"]["code"] == 404)

    def test_local_hud_rejects_proxy(self):
        self.authenticate("admin", "admin")
        options = dict(odoo_devtools="True", odoo_devtools_database=self.env.cr.dbname,
                       odoo_devtools_mode="local", proxy_mode=False)
        with patch.dict(config.options, options):
            response = self.url_open("/web/session/get_session_info", headers={"X-Forwarded-For": "127.0.0.1"},
                                     json={"jsonrpc": "2.0", "params": {}})
            self.assertEqual(response.json()["result"]["odoo_devtools"], {"enabled": False})
            self.assertNotIn("X-Odoo-SQL-Queries", response.headers)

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
            self.assertNotIn("switch_enabled", payload)
            self.assertNotIn("boot_pid", payload)

    def test_debug_disabled(self):
        with patch.dict(config.options, {"odoo_devtools": "False"}):
            response = self.url_open("/web/login")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("X-Odoo-SQL-Queries", response.headers)
            self.assertNotIn("X-Odoo-DevTools-Runtime-Token", response.headers)

    def test_switch_off(self):
        with patch.dict(config.options, LOCAL_SETTINGS):
            res = self.url_open("/odoo_devtools/switch?user_id=2", allow_redirects=False)
            self.assertIn(res.status_code, (404, 405))
            res = self.url_open("/web/login", allow_redirects=False)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("/odoo_devtools/switch", res.text)
            self.assertNotIn("X-Odoo-SQL-Queries", res.headers)
            self.assertNotIn("X-Odoo-DevTools-Runtime-Token", res.headers)
