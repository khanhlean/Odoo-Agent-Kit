import logging

from odoo import http
from odoo.addons.web.controllers.session import Session
from odoo.exceptions import AccessError
from odoo.http import request
from werkzeug.exceptions import Forbidden

from ..models.grant import SESSION_KEY

_logger = logging.getLogger(__name__)


class SupportLogout(Session):
    # A support logout must close its audit record in the same transaction.
    @http.route(readonly=lambda self, rule, args: not request.session.get(SESSION_KEY))
    def logout(self, redirect='/odoo'):
        return super().logout(redirect=redirect)


class Support(http.Controller):
    def _actor(self):
        if request.session.get(SESSION_KEY) or request.session.get('devtools_from_uid'):
            raise Forbidden(request.env._('Return to your original account first.'))
        if not request.session.uid or not request.env.user._devtools_scopes():
            raise Forbidden(request.env._('You do not have permission to switch accounts.'))
        return request.env.user

    def _render(self, values):
        response = request.render('odoo_devtools.support_page', values)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    def _redirect_after_switch(self, location):
        if request.httprequest.accept_mimetypes.best == 'application/json':
            response = request.make_json_response({'redirect': location})
            response.headers['Cache-Control'] = 'no-store'
            return response
        return request.redirect(location)

    def _targets(self, actor, search=''):
        users = request.env['res.users'].sudo()
        domain = [('active', '=', True), ('id', 'not in', [1, actor.id])]
        scopes = actor._devtools_scopes()
        if scopes == {'portal'}:
            domain.append(('share', '=', True))
        elif scopes == {'internal'}:
            domain.append(('share', '=', False))
        if search:
            domain += ['|', ('name', 'ilike', search[:100]), ('login', 'ilike', search[:100])]
        eligible = []
        for target in users.search(domain, order='name', limit=300):
            try:
                actor._devtools_check_target(target)
            except AccessError:
                continue
            eligible.append(target)
        return eligible

    @http.route('/odoo_devtools/impersonation/options', type='jsonrpc', auth='user', readonly=True)
    def options(self, search='', **kw):
        actor = self._actor()
        return {'targets': [{'id': target.id, 'name': target.name, 'login': target.login}
                            for target in self._targets(actor, search)],
                'csrf_token': request.csrf_token()}

    @http.route('/odoo_devtools/impersonation/return_options', type='jsonrpc', auth='user', readonly=True)
    def return_options(self, **kw):
        request.env['devtools.impersonation.grant']._from_session(request.session)
        return {'csrf_token': request.csrf_token()}

    @http.route('/odoo_devtools/impersonation', type='http', auth='user', methods=['GET'], sitemap=False)
    def page(self, target_id=None, search='', **kw):
        actor = self._actor()
        return self._render({'actor': actor, 'targets': self._targets(actor, search), 'search': search,
                             'selected': int(target_id) if str(target_id or '').isdigit() else False,
                             'error': False})

    def _establish(self, user, marker=None):
        # Use core finalize for context/token, then force a hard rotation and rebuild the request environment.
        request.session.logout(keep_db=True)
        request.session['pre_login'] = user.login
        request.session['pre_uid'] = user.id
        request.session.finalize(request.env)
        if marker:
            request.session[SESSION_KEY] = marker
        request.update_env(user=user.id, context=dict(request.session.context), su=False)
        request.future_response.set_cookie('cids', str(user.company_id.id), samesite='Lax')
        request.future_response.set_cookie('td_id', '', max_age=0, httponly=True, samesite='Lax')

    @http.route('/odoo_devtools/impersonation/start', type='http', auth='user', methods=['POST'], csrf=True,
                sitemap=False, readonly=False)
    def start(self, target_id=None, **kw):
        actor = self._actor()
        if not str(target_id or '').isdigit():
            raise Forbidden(request.env._('Invalid target account.'))
        target = request.env['res.users'].sudo().browse(int(target_id)).exists()
        if not target:
            raise Forbidden(request.env._('Account is not eligible.'))
        try:
            actor._devtools_check_target(target)
            grant, marker = request.env['devtools.impersonation.grant']._start(
                actor, target, request.session)
        except AccessError:
            _logger.warning('SUPPORT_START_DENIED actor=%s target=%s', actor.id, target.id)
            raise Forbidden(request.env._('The target account is outside your switch permissions.')) from None
        self._establish(target, marker)
        return self._redirect_after_switch('/odoo' if target._is_internal() else '/my')

    @http.route('/odoo_devtools/impersonation/return', type='http', auth='user', methods=['GET'], sitemap=False)
    def return_page(self, **kw):
        grant = request.env['devtools.impersonation.grant']._from_session(request.session)
        return self._render({'returning': True, 'grant': grant})

    @http.route('/odoo_devtools/impersonation/stop', type='http', auth='user', methods=['POST'], csrf=True,
                sitemap=False, readonly=False)
    def stop(self, **kw):
        grant = request.env['devtools.impersonation.grant']._from_session(request.session)
        actor = grant.actor_id
        grant._finish('returned', 'Returned to original account')
        self._establish(actor)
        return self._redirect_after_switch('/odoo')
