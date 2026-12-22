from datetime import timedelta
from unittest.mock import patch

from odoo.tools import config

from lxml import html

from odoo import Command, fields, http
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged, new_test_user

from ..models.grant import SESSION_KEY, internal_audit


@tagged('post_install', '-at_install')
class TestPolicy(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        settings = patch.dict(config.options, dict(odoo_devtools="True", odoo_devtools_mode="staging",
                                                   odoo_devtools_database=cls.env.cr.dbname))
        settings.start()
        cls.addClassCleanup(settings.stop)
        cls.actor = new_test_user(cls.env, login='support_policy', groups='base.group_user,odoo_devtools.group_all')
        cls.internal = new_test_user(cls.env, login='support_internal', groups='base.group_user')
        cls.portal = new_test_user(cls.env, login='support_portal', groups='base.group_portal')
        cls.protected = new_test_user(cls.env, login='support_protected', groups='base.group_system')

    def test_internal_target_cannot_expand_permissions(self):
        self.internal.group_ids += self.env.ref("base.group_partner_manager")
        with self.assertRaises(AccessError):
            self.actor._devtools_check_target(self.internal)

    def test_target_company_outside_actor_scope(self):
        company = self.env["res.company"].create({"name": "Unrelated test tenant"})
        self.internal.company_ids += company
        with self.assertRaises(AccessError):
            self.actor._devtools_check_target(self.internal)

    def test_feature_requires_enabled_database(self):
        for opts in ({"odoo_devtools_database": ""}, {"odoo_devtools": "False"},
                     {"odoo_devtools_mode": "unknown"}):
            with patch.dict(config.options, opts):
                with self.assertRaises(AccessError):
                    self.actor._devtools_check_target(self.internal)

    def test_scope_and_protected_targets(self):
        self.assertTrue(self.actor._devtools_check_target(self.internal))
        self.assertTrue(self.actor._devtools_check_target(self.portal))
        for target in [self.protected, self.env.ref('base.user_root'), self.env.ref('base.public_user'), self.actor]:
            with self.assertRaises(AccessError):
                self.actor._devtools_check_target(target)
        portal_actor = new_test_user(self.env, login='support_only_portal',
                                    groups='base.group_user,odoo_devtools.group_portal')
        self.assertTrue(portal_actor._devtools_check_target(self.portal))
        with self.assertRaises(AccessError):
            portal_actor._devtools_check_target(self.internal)
        internal_actor = new_test_user(self.env, login='support_only_internal',
                                      groups='base.group_user,odoo_devtools.group_internal')
        with self.assertRaises(AccessError):
            internal_actor._devtools_check_target(self.portal)
        with self.assertRaises(AccessError):
            self.internal._devtools_check_target(self.portal)
        with self.assertRaises(AccessError):
            self.portal._devtools_check_target(self.internal)

    def test_odoo_admin_can_assign_support_permissions(self):
        admin = new_test_user(self.env, login='support_settings_admin', groups='base.group_system')
        group = self.env.ref('odoo_devtools.group_all')
        admin.with_user(admin).write({'group_ids': [Command.link(group.id)]})
        self.assertTrue(admin.with_user(admin).has_group('odoo_devtools.group_all'))
        group.with_user(admin).write({'name': 'Support All Accounts'})
        self.assertFalse(self.internal.with_user(self.internal)._devtools_can_manage_permissions())
        self.assertFalse(self.internal.with_user(self.internal).sudo()._devtools_can_manage_permissions())

    def test_manager_does_not_imply_switch_scope_and_conflicts_are_rejected(self):
        manager = new_test_user(self.env, login='audit_manager',
                               groups='base.group_user,odoo_devtools.group_manager')
        self.assertEqual(manager._devtools_scopes(), set())
        manager.group_ids += self.env.ref('odoo_devtools.group_portal')
        self.assertEqual(manager._devtools_scopes(), {'portal'})
        with self.assertRaises(AccessError):
            manager._devtools_check_target(self.internal)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            manager.group_ids += self.env.ref('odoo_devtools.group_internal')

    def _grant(self):
        session = http.Session(http.get_default_session(), 'A' * 84)
        session.uid = self.actor.id
        grant, marker = self.env['devtools.impersonation.grant']._start(self.actor, self.internal, session)
        session.uid = self.internal.id
        session[SESSION_KEY] = marker
        return grant, session

    def test_revocation_expiry_and_authentication_changes(self):
        grant, session = self._grant()
        grant._validate(session)
        self.actor.password = 'changed-test-password'
        with self.assertRaises(AccessError):
            grant._validate(session)

    def test_expiry_and_target_changes(self):
        grant, session = self._grant()
        with internal_audit():
            grant.expires_at = fields.Datetime.now() - timedelta(seconds=1)
        with self.assertRaises(AccessError):
            grant._validate(session)

    def test_target_password_revokes(self):
        grant, session = self._grant()
        self.internal.password = 'new-target-password'
        with self.assertRaises(AccessError):
            grant._validate(session)

    def test_scope_revocation(self):
        grant, session = self._grant()
        self.actor.group_ids = self.env.ref('base.group_user')
        with self.assertRaises(AccessError):
            grant._validate(session)

    def test_untrusted_context_and_audit_immutability(self):
        grant, session = self._grant()
        model = self.env['devtools.impersonation.grant'].sudo().with_context(devtools_impersonation_internal=True)
        with self.assertRaises(AccessError):
            model.create({'actor_id': self.actor.id, 'target_id': self.internal.id})
        with self.assertRaises(AccessError):
            grant.write({'expires_at': False})
        with self.assertRaises(AccessError):
            grant.unlink()
        with self.assertRaises(AccessError):
            grant.event_ids.write({'operation': 'tampered'})
        with self.assertRaises(AccessError):
            grant.oca_log_id.write({'user_id': self.internal.id})
        session[SESSION_KEY]['binding'] = 'forged'
        with self.assertRaises(AccessError):
            model._from_session(session)


@tagged('post_install', '-at_install')
class TestSupportHttp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        settings = patch.dict(config.options, dict(odoo_devtools="True", odoo_devtools_mode="staging",
                                                   odoo_devtools_database=cls.env.cr.dbname))
        settings.start()
        cls.addClassCleanup(settings.stop)
        cls.actor = new_test_user(cls.env, login='support_http', password='support-http-password',
                                 groups='base.group_user,base.group_partner_manager,odoo_devtools.group_manager,odoo_devtools.group_all')
        cls.target = new_test_user(cls.env, login='target_http', groups='base.group_user,base.group_partner_manager')
        cls.portal = new_test_user(cls.env, login='portal_http', groups='base.group_portal')

    def _login(self, actor=None):
        actor = actor or self.actor
        self.authenticate(actor.login, 'support-http-password')

    def _csrf(self, path='/odoo_devtools/impersonation'):
        response = self.url_open(path)
        self.assertEqual(response.status_code, 200, response.text[:1000])
        return html.fromstring(response.content).xpath('//input[@name="csrf_token"]/@value')[0]

    def _start(self, target=None):
        csrf = self._csrf()
        return self.url_open('/odoo_devtools/impersonation/start', data={
            'csrf_token': csrf, 'target_id': (target or self.target).id,
        }, allow_redirects=False)

    def _rpc(self, model, method, args, kwargs=None):
        return self.url_open('/web/dataset/call_kw', json={
            'jsonrpc': '2.0', 'id': 1, 'params': {'model': model, 'method': method,
                                              'args': args, 'kwargs': kwargs or {}},
        }).json()

    def test_http_transition_target_ownership_and_return(self):
        self._login()
        initial = self.url_open('/web/session/get_session_info', json={'jsonrpc': '2.0', 'params': {}}).json()['result']
        self.assertTrue(initial['is_devtools_operator'])
        original_sid = self.session.sid
        response = self._start()
        self.assertEqual(response.status_code, 303, response.text[:1000])
        info = self.url_open('/web/session/get_session_info', json={'jsonrpc': '2.0', 'params': {}}).json()['result']
        self.assertEqual(info['uid'], self.target.id)
        self.assertFalse(info['is_devtools_operator'])
        self.assertEqual(info['devtools_from_uid'], self.actor.id)
        self.assertNotEqual(original_sid, self.opener.cookies.get('session_id'))
        result = self._rpc('res.partner', 'create', [{'name': 'Support ownership test'}])
        self.assertIn('result', result, str(result))
        partner = self.env['res.partner'].browse(result['result'])
        partner.invalidate_recordset()
        self.assertEqual(partner.create_uid, self.target)
        self.assertIn('result', self._rpc('res.partner', 'write', [[partner.id], {'name': 'Support edited'}]))
        partner.invalidate_recordset()
        self.assertEqual(partner.write_uid, self.target)
        message_result = self._rpc('res.partner', 'message_post', [[partner.id]],
                                   {'body': 'Support message', 'message_type': 'comment',
                                    'subtype_xmlid': 'mail.mt_note'})
        self.assertIn('result', message_result, str(message_result))
        message = self.env['mail.message'].browse(message_result['result'])
        message.invalidate_recordset()
        self.assertEqual(message.author_id, self.target.partner_id)
        self.assertNotIn('Logged in as', message.body)
        audit = self.env['devtools.impersonation.event'].search([('model_name', '=', 'res.partner'),
                                                            ('operation', '=', 'create')], limit=1)
        self.assertEqual(audit.actor_id, self.actor)
        self.assertEqual(audit.target_id, self.target)
        self.assertIn('error', self._rpc('res.users', 'write', [[self.target.id], {'signature': 'forged'}]))
        self.assertIn('error', self._rpc('res.users.apikeys.description', 'create', [{'name': 'Forbidden API key'}]))
        self.assertIn('error', self._rpc('res.users', 'devtools_impersonate_login', [[self.portal.id]]))
        csrf = self._csrf('/odoo_devtools/impersonation/return')
        stopped = self.url_open('/odoo_devtools/impersonation/stop', data={'csrf_token': csrf}, allow_redirects=False)
        self.assertEqual(stopped.status_code, 303, stopped.text[:1000])
        info = self.url_open('/web/session/get_session_info', json={'jsonrpc': '2.0', 'params': {}}).json()['result']
        self.assertEqual(info['uid'], self.actor.id)
        self.assertFalse(info['devtools_from_uid'])

    def test_support_rejects_malformed_rpc_parameters(self):
        self._login()
        self.assertEqual(self._start().status_code, 303)
        for params in ([], {'model': 1}, {'model': 'res.users', 'method': []}):
            with self.subTest(params=params):
                response = self.url_open('/web/session/get_session_info', json={
                    'jsonrpc': '2.0', 'id': 1, 'params': params,
                }).json()
                self.assertEqual(response['error']['data']['name'], 'odoo.exceptions.AccessError')

    def test_support_cannot_change_target_email(self):
        self._login()
        self.assertEqual(self._start().status_code, 303)
        partner = self.target.partner_id
        self.assertIn("error", self._rpc("res.partner", "write", [[partner.id], {"email": "blocked@example.org"}]))
        partner.invalidate_recordset()
        self.assertNotEqual(partner.email, "blocked@example.org")

    def test_portal_transition_return_and_unchanged_mail_author(self):
        self._login()
        response = self._start(self.portal)
        self.assertEqual(response.status_code, 303, response.text[:1000])
        self.assertEqual(response.headers['Location'], '/my')
        self.assertEqual(self.url_open('/my').status_code, 200)
        csrf = self._csrf('/odoo_devtools/impersonation/return')
        response = self.url_open('/odoo_devtools/impersonation/stop', data={'csrf_token': csrf}, allow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text[:1000])

    def test_first_webclient_boot_initializes_odoobot_without_security_access(self):
        if 'odoobot_state' not in self.target._fields:
            self.skipTest('mail_bot is not installed')
        self.target.odoobot_state = 'not_initialized'
        self.env.cr.flush()
        self._login()
        self.assertEqual(self._start().status_code, 303)
        response = self.url_open('/odoo', allow_redirects=False)
        self.assertEqual(response.status_code, 200, response.text[:1000])
        self.assertTrue(self._rpc('res.users', 'has_group', [self.target.id, 'base.group_user'])['result'])
        self.assertFalse(self._rpc('res.users', 'has_group', [self.target.id, 'odoo_devtools.group_manager'])['result'])
        self.target.invalidate_recordset()
        self.assertEqual(self.target.odoobot_state, 'onboarding_emoji')
        denied = self._rpc('res.users', 'write', [[self.target.id], {'odoobot_state': 'idle'}],
                           {'context': {'devtools_impersonation_bootstrap_user': self.target.id}})
        self.assertIn('error', denied)

    def test_external_impersonation_provider_takes_precedence(self):
        self._login()
        environment = type(self.env)
        contains = environment.__contains__

        def with_provider(env, model):
            return model == "impersonate.log" or contains(env, model)

        with patch.object(environment, "__contains__", with_provider):
            self.assertEqual(self.actor._devtools_scopes(), set())
            self.assertEqual(self.url_open("/odoo_devtools/impersonation").status_code, 403)
            response = self.url_open("/odoo_devtools/impersonation/options", json={
                "jsonrpc": "2.0", "params": {},
            })
            self.assertIn("error", response.json())

    def test_dialog_options_and_direct_post_return(self):
        self._login()
        options = self.url_open('/odoo_devtools/impersonation/options', json={
            'jsonrpc': '2.0', 'params': {'search': self.target.login},
        }).json()['result']
        self.assertEqual([target['id'] for target in options['targets']], [self.target.id])
        response = self.url_open('/odoo_devtools/impersonation/start', data={
            'csrf_token': options['csrf_token'], 'target_id': self.target.id,
        }, headers={'Accept': 'application/json'})
        self.assertEqual(response.status_code, 200, response.text[:1000])
        self.assertEqual(response.json()['redirect'], '/odoo')
        grant = self.env['devtools.impersonation.grant'].search([('actor_id', '=', self.actor.id)], limit=1)
        self.assertIn('error', self.url_open('/odoo_devtools/impersonation/options', json={
            'jsonrpc': '2.0', 'params': {},
        }).json())
        options = self.url_open('/odoo_devtools/impersonation/return_options', json={
            'jsonrpc': '2.0', 'params': {},
        }).json()['result']
        self.assertEqual(self.url_open('/odoo_devtools/impersonation/stop', data={'probe': 'no csrf'}).status_code, 400)
        response = self.url_open('/odoo_devtools/impersonation/stop', data={'csrf_token': options['csrf_token']},
                                 headers={'Accept': 'application/json'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['redirect'], '/odoo')
        grant.invalidate_recordset()
        self.assertEqual(grant.state, 'returned')

    def test_dialog_respects_portal_and_internal_scopes(self):
        for scope, included, excluded in [('portal', self.portal, self.target),
                                          ('internal', self.target, self.portal)]:
            actor = new_test_user(self.env, login='dialog_scope_' + scope,
                                 password='support-http-password',
                                 groups='base.group_user,base.group_partner_manager,odoo_devtools.group_' + scope)
            self._login(actor)
            options = self.url_open('/odoo_devtools/impersonation/options', json={
                'jsonrpc': '2.0', 'params': {},
            }).json()['result']
            ids = {target['id'] for target in options['targets']}
            self.assertIn(included.id, ids)
            self.assertNotIn(excluded.id, ids)

    def test_downgrade_all_to_portal_blocks_forged_internal_post(self):
        groups = self.actor.group_ids - self.env.ref('odoo_devtools.group_all')
        self.actor.group_ids = groups | self.env.ref('odoo_devtools.group_portal')
        self.env.cr.flush()
        self._login()
        options = self.url_open('/odoo_devtools/impersonation/options', json={
            'jsonrpc': '2.0', 'params': {},
        }).json()['result']
        self.assertIn(self.portal.id, {target['id'] for target in options['targets']})
        self.assertNotIn(self.target.id, {target['id'] for target in options['targets']})
        response = self.url_open('/odoo_devtools/impersonation/start', data={
            'csrf_token': options['csrf_token'], 'target_id': self.target.id,
        }, allow_redirects=False)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._start(self.portal).status_code, 303)

    def test_get_csrf_and_no_scope_denied(self):
        self._login()
        self.assertEqual(self.url_open('/odoo_devtools/impersonation/start', allow_redirects=False).status_code, 405)
        self.assertEqual(self.url_open('/odoo_devtools/impersonation/start', data={'target_id': self.target.id,
                                                                       'reason': 'No CSRF'}).status_code, 400)
        self._login(self.target)
        self.assertEqual(self.url_open('/odoo_devtools/impersonation').status_code, 403)

    def test_completed_login_switches_without_password_and_revocation(self):
        self.authenticate(self.actor.login, 'support-http-password')
        self.assertEqual(self._start().status_code, 303)
        grant = self.env['devtools.impersonation.grant'].search([('actor_id', '=', self.actor.id),
                                                            ('state', '=', 'active')], limit=1)
        grant.with_user(self.actor).action_revoke()
        self.env.cr.flush()
        info = self.url_open('/web/session/get_session_info', json={'jsonrpc': '2.0', 'params': {}}).json()
        self.assertIn('error', info)
        self.assertEqual(info['error']['code'], 100)
        self.assertEqual(self.url_open('/web/login').status_code, 200)

    def test_expired_support_session_reaches_login_without_redirect_loop(self):
        self._login()
        self.assertEqual(self._start().status_code, 303)
        switched_sid = self.opener.cookies.get('session_id')
        grant = self.env['devtools.impersonation.grant'].search([('actor_id', '=', self.actor.id)], limit=1)
        with internal_audit():
            grant.expires_at = fields.Datetime.now() - timedelta(seconds=1)
        self.env.cr.flush()
        response = self.url_open('/my', allow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertIn('/web/login', response.headers['Location'])
        self.assertNotEqual(switched_sid, self.opener.cookies.get('session_id'))
        self.assertEqual(self.url_open(response.headers['Location']).status_code, 200)
        persisted = http.root.session_store.get(self.opener.cookies.get('session_id'))
        self.assertFalse(persisted.uid)
        self.assertFalse(persisted.get(SESSION_KEY))

    def test_legacy_support_session_without_uid_is_cleared(self):
        self.authenticate(None, None, session_extra={'devtools_from_uid': self.actor.id})
        response = self.url_open('/web/login', allow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.url_open(response.headers['Location']).status_code, 200)

    def test_pending_mfa_and_unauthenticated_denied(self):
        self.authenticate(None, None, session_extra={'pre_uid': self.actor.id, 'pre_login': self.actor.login})
        response = self.url_open('/odoo_devtools/impersonation', allow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertIn('/web/login', response.headers['Location'])
        self.assertEqual(self.url_open(response.headers['Location']).status_code, 200)

    def test_direct_protected_target_and_old_session_denied(self):
        self._login()
        old_sid = self.session.sid
        csrf = self._csrf()
        response = self.url_open('/odoo_devtools/impersonation/start', data={
            'csrf_token': csrf, 'target_id': self.env.ref('base.user_root').id})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._start().status_code, 303)
        # Simulate a concurrent request restoring the pre-switch actor session file.
        http.root.session_store.save(self.session)
        self.opener.cookies.clear()
        self.opener.cookies.set('session_id', old_sid)
        response = self.url_open('/odoo_devtools/impersonation', allow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertIn('/web/login', response.headers['Location'])
        self.assertEqual(self.url_open(response.headers['Location']).status_code, 200)

    def test_completed_mfa_session_does_not_require_another_code(self):
        if 'totp_secret' not in self.actor._fields:
            self.skipTest('auth_totp is not installed')
        self.actor.totp_secret = 'JBSWY3DPEHPK3PXP'
        # HttpCase establishes an already completed login, as after normal MFA.
        self._login()
        self.assertEqual(self._start().status_code, 303)

    def test_logout_closes_grant(self):
        self._login()
        self.assertEqual(self._start().status_code, 303)
        self.url_open('/web/session/logout', allow_redirects=False)
        grant = self.env['devtools.impersonation.grant'].search([('actor_id', '=', self.actor.id)], limit=1)
        grant.invalidate_recordset()
        self.assertEqual(grant.state, 'revoked')
