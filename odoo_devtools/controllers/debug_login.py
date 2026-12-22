# -*- coding: utf-8 -*-

from werkzeug.exceptions import NotFound

from odoo import http
from odoo.addons.web.controllers import home as web_home
from odoo.http import request

from ..query_trace import QUERY_TRACE_STORE


class Home(web_home.Home):
    def _admin_service(self):
        service = request.env["odoo.devtools.login.service"]
        if not service._hud_available():
            raise NotFound()
        return service

    def _login_redirect(self, uid, redirect=None):
        redirect_url = super()._login_redirect(uid, redirect=redirect)
        return request.env["odoo.devtools.login.service"]._apply_first_login_debug(redirect_url)

    @http.route(
        "/odoo_devtools/payload",
        type="jsonrpc",
        auth="user",
        readonly=True,
    )
    def odoo_devtools_payload(self):
        return self._admin_service()._get_backend_menu_payload()

    @http.route(
        "/odoo_devtools/view_info",
        type="jsonrpc",
        auth="user",
        readonly=True,
    )
    def odoo_devtools_view_info(self, view_id=None):
        return self._admin_service()._get_view_technical_info(view_id)

    @http.route(
        "/odoo_devtools/runtime",
        type="jsonrpc",
        auth="user",
        readonly=True,
    )
    def odoo_devtools_runtime(self):
        return self._admin_service()._get_runtime_payload()

    @http.route(
        "/odoo_devtools/query_trace",
        type="jsonrpc",
        auth="user",
        readonly=True,
    )
    def odoo_devtools_query_trace(self, trace_id=None):
        self._admin_service()
        return QUERY_TRACE_STORE.get(trace_id, owner=(request.db, request.env.uid))

    @http.route(
        "/odoo_devtools/test_nplusone",
        type="jsonrpc",
        auth="user",
        readonly=True,
    )
    def odoo_devtools_test_nplusone(self):
        service = self._admin_service()
        if not service._is_available():
            raise NotFound()
        return service._run_nplusone_probe()
