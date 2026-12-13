# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import config

TOOLS_ON_SWITCH_OFF = {
    "local_debug": "True",
    "local_debug_localhost_only": "False",
    "local_debug_switch": "False",
    "local_debug_auto": "True",
}
TOOLS_ON_SWITCH_DEFAULT = {
    "local_debug": "True",
    "local_debug_localhost_only": "False",
}


@tagged("post_install", "-at_install", "local_debug")
class TestLocalDebugSwitchFlag(TransactionCase):
    def _service(self):
        return self.env["local.debug.login.service"].sudo()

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
            self.assertFalse(service.get_session_payload()["switch_enabled"])

    def test_switch_defaults_on_for_local_machines(self):
        # config.options is a ChainMap: odoo.conf values stay in a lower layer, so mask the
        # key with "" (read as unset) instead of deleting it.
        with patch.dict(config.options, {**TOOLS_ON_SWITCH_DEFAULT, "local_debug_switch": ""}):
            service = self._service()
            self.assertTrue(service.is_switch_available())
            self.assertTrue(service._get_payload()["internal_users"])


@tagged("post_install", "-at_install", "local_debug")
class TestLocalDebugSqlConsoleAccess(TransactionCase):
    def test_sql_console_admin_only(self):
        user = new_test_user(self.env, login="ld_plain_user", groups="base.group_user")
        rpc = self.env["local_debug.sql_console.rpc"]
        with patch.dict(config.options, TOOLS_ON_SWITCH_OFF):
            with self.assertRaises(AccessError):
                rpc.with_user(user).execute_query("SELECT 1")
            result = rpc.with_user(self.env.ref("base.user_admin")).execute_query("SELECT 1")
            self.assertTrue(result)

    def test_sql_console_off_when_local_debug_off(self):
        with patch.dict(config.options, {"local_debug": "False"}):
            with self.assertRaises(AccessError):
                self.env["local_debug.sql_console.rpc"].with_user(
                    self.env.ref("base.user_admin")
                ).execute_query("SELECT 1")


@tagged("post_install", "-at_install", "local_debug")
class TestLocalDebugSwitchRoute(HttpCase):
    def test_switch_route_404_when_switch_off(self):
        with patch.dict(config.options, TOOLS_ON_SWITCH_OFF):
            res = self.url_open("/local_debug/switch?user_id=2", allow_redirects=False)
            self.assertEqual(res.status_code, 404)
            res = self.url_open("/web/login", allow_redirects=False)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("/local_debug/switch", res.text)
