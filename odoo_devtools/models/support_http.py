import logging

from odoo import models
from odoo.exceptions import AccessError
from odoo import http
from odoo.http import request

from .grant import SESSION_KEY, digest
from .audit import SECURITY_MODELS

_logger = logging.getLogger(__name__)


class SupportSessionExpired(http.SessionExpiredException):
    """An invalid delegation must also clear its persisted browser session."""


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _get_translation_frontend_modules_name(cls):
        return super()._get_translation_frontend_modules_name() + ['odoo_devtools']

    @classmethod
    def _authenticate(cls, endpoint):
        # Validate before core authentication can clear a revoked target's session provenance.
        if request.session.get('devtools_from_uid'):
            raise SupportSessionExpired(request.env._('Legacy support session ended. Sign in again.'))
        if request.session.get(SESSION_KEY):
            try:
                request.env['devtools.impersonation.grant']._from_session(request.session)
                request._devtools_support_marker = dict(request.session[SESSION_KEY])
            except AccessError:
                _logger.warning('SUPPORT_DENIED expired/revoked/invalid delegation uid=%s', request.session.uid)
                raise SupportSessionExpired(request.env._('Support session ended. Sign in again.'))
        elif request.session.uid and request.env['devtools.impersonation.grant'].sudo().search_count([
                ('origin_hash', '=', digest(request.session.sid[:42]))]):
            # Old actor sessions cannot resurrect after a transition, even if a stale request saved them.
            raise SupportSessionExpired(request.env._('Old browser session ended. Sign in again.'))
        return super()._authenticate(endpoint)

    @classmethod
    def _handle_error(cls, exception):
        response = super()._handle_error(exception)
        if isinstance(exception, SupportSessionExpired):
            # Error responses skip _post_dispatch/_save_session. HTTP core normally
            # rotates a connected session itself; JSON-RPC does not log it out.
            if request.session.uid or request.session.get(SESSION_KEY) or request.session.get('devtools_from_uid'):
                request.session.logout(keep_db=True)
            if request.session.should_rotate:
                http.root.session_store.rotate(request.session, request.env)
                response.set_cookie('session_id', request.session.sid,
                                    max_age=http.get_session_max_inactivity(request.env), httponly=True)
        return response

    @classmethod
    def _pre_dispatch(cls, rule, args):
        if request.session.get(SESSION_KEY) and request.httprequest.mimetype in ('application/json', 'application/json-rpc'):
            data = request.get_json_data()
            params = data.get('params', {}) if isinstance(data, dict) else {}
            if not isinstance(params, dict) or any(
                    not isinstance(params.get(key, ''), str) for key in ('model', 'method')):
                raise AccessError(request.env._('Invalid support request.'))
            model = params.get('model', '')
            if model in SECURITY_MODELS or model.startswith(
                    ('auth_', 'auth.', 'res.users.apikeys', 'devtools.impersonation.')):
                reads = {'read', 'search', 'search_read', 'web_search_read', 'web_read', 'name_search',
                         'fields_get', 'get_views', 'get_view', 'search_count', 'context_get', 'read_group',
                         'devtools_back_to_origin_login'}
                if model == 'res.users':
                    reads.update({'has_group', 'has_groups'})
                if params.get('method') not in reads:
                    raise AccessError(request.env._('Security actions are disabled during a support session.'))
        return super()._pre_dispatch(rule, args)

    def _devtools_session_info(self):
        if not request or not request.session.get(SESSION_KEY):
            return {'devtools_from_uid': False}
        grant = self.env['devtools.impersonation.grant']._from_session(request.session)
        return {'devtools_from_uid': grant.actor_id.id, 'devtools_support': {
            'actor': grant.actor_id.name, 'target': grant.target_id.name,
            'expires_at': str(grant.expires_at),
        }}

    def session_info(self):
        result = super().session_info()
        result['is_devtools_operator'] = request.env.user._is_devtools_operator()
        result.update(self._devtools_session_info())
        return result

    def get_frontend_session_info(self):
        result = super().get_frontend_session_info()
        result.update(request.env['ir.http']._devtools_session_info())
        return result

    @classmethod
    def _post_dispatch(cls, response):
        marker = getattr(request, '_devtools_support_marker', None)
        if marker and not request.session.get(SESSION_KEY):
            grant = request.env['devtools.impersonation.grant'].sudo().browse(marker['id']).exists()
            if grant:
                grant._finish('revoked', 'Session logged out or authentication replaced')
        result = super()._post_dispatch(response)
        if request.session.get(SESSION_KEY):
            response.headers['Cache-Control'] = 'no-store'
        return result
