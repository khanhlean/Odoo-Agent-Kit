"""Server-owned delegation state; client context never grants internal access."""
import hashlib
import logging
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.tools.misc import consteq

_logger = logging.getLogger(__name__)
INTERNAL = ContextVar('devtools_impersonation_internal', default=False)
BOOTSTRAP_USER = ContextVar('devtools_impersonation_bootstrap_user', default=None)
SESSION_KEY = 'devtools_impersonation'
SESSION_MINUTES = 30


@contextmanager
def internal_audit():
    token = INTERNAL.set(True)
    try:
        yield
    finally:
        INTERNAL.reset(token)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def verifier(user, salt):
    # Core caches by sid alone. Distinct user salts prevent cross-user cache collisions.
    return user.sudo()._compute_session_token(f'{salt}:{user.id}')


class SupportGrant(models.Model):
    _name = 'devtools.impersonation.grant'
    _description = 'Support Session'
    _order = 'id desc'

    actor_id = fields.Many2one('res.users', required=True, readonly=True, ondelete='restrict')
    target_id = fields.Many2one('res.users', required=True, readonly=True, ondelete='restrict')
    state = fields.Selection([('active', 'Active'), ('returned', 'Returned'), ('revoked', 'Revoked')],
                             required=True, default='active', readonly=True)
    started_at = fields.Datetime(required=True, readonly=True)
    expires_at = fields.Datetime(required=True, readonly=True)
    ended_at = fields.Datetime(readonly=True)
    end_reason = fields.Char(readonly=True)
    oca_log_id = fields.Many2one('devtools.impersonate.log', readonly=True)
    binding_hash = fields.Char(readonly=True, groups='base.group_system')
    origin_hash = fields.Char(readonly=True, index=True, groups='base.group_system')
    verifier_salt = fields.Char(readonly=True, groups='base.group_system')
    actor_verifier = fields.Char(readonly=True, groups='base.group_system')
    target_verifier = fields.Char(readonly=True, groups='base.group_system')
    assured_at = fields.Float(readonly=True, groups='base.group_system')
    event_ids = fields.One2many('devtools.impersonation.event', 'grant_id', readonly=True)

    _origin_unique = models.Constraint('UNIQUE(origin_hash)', 'This browser session already started support.')

    @api.model_create_multi
    def create(self, vals_list):
        if not INTERNAL.get():
            raise AccessError(self.env._('Support sessions can only be created by the authenticated controller.'))
        return super().create(vals_list)

    def write(self, vals):
        if not INTERNAL.get():
            raise AccessError(self.env._('Support session audit is protected.'))
        return super().write(vals)

    def unlink(self):
        raise AccessError(self.env._('Support session audit cannot be deleted.'))

    @api.model
    def _start(self, actor, target, session):
        actor._devtools_check_target(target)
        if session.get(SESSION_KEY) or session.get('devtools_from_uid'):
            raise AccessError(self.env._('Return to your original account before switching again.'))
        # Serialize starts from one actor; uniqueness prevents resurrection of the old browser session.
        actor.sudo().lock_for_update()
        origin_hash = digest(session.sid[:42])
        if self.sudo().search_count([('origin_hash', '=', origin_hash)]):
            raise AccessError(self.env._('This browser session is no longer eligible. Sign in again.'))
        binding, salt = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = fields.Datetime.now()
        with internal_audit():
            log = self.env['devtools.impersonate.log'].sudo().create({
                'user_id': actor.id, 'impersonated_partner_id': target.partner_id.id, 'date_start': now,
            })
            grant = self.sudo().create({
                'actor_id': actor.id, 'target_id': target.id,
                'started_at': now, 'expires_at': now + timedelta(minutes=SESSION_MINUTES),
                'binding_hash': digest(binding), 'origin_hash': origin_hash, 'verifier_salt': salt,
                'actor_verifier': verifier(actor, salt),
                'target_verifier': verifier(target, salt), 'oca_log_id': log.id,
            })
            grant._event('start')
        return grant, {'id': grant.id, 'binding': binding}

    @api.model
    def _from_session(self, session, validate=True):
        marker = session.get(SESSION_KEY)
        if not isinstance(marker, dict) or not isinstance(marker.get('id'), int):
            raise AccessError(self.env._('Invalid support session.'))
        grant = self.sudo().browse(marker['id']).exists()
        binding = marker.get('binding', '')
        if not grant or not isinstance(binding, str) or not consteq(grant.binding_hash, digest(binding)):
            raise AccessError(self.env._('Invalid support session.'))
        if validate:
            grant._validate(session)
        return grant

    def _validate(self, session):
        self.ensure_one()
        if self.state != 'active' or session.uid != self.target_id.id or self.expires_at <= fields.Datetime.now():
            raise AccessError(self.env._('Support session ended. Sign in again.'))
        self.actor_id._devtools_check_target(self.target_id)
        for user, expected in [(self.actor_id, self.actor_verifier), (self.target_id, self.target_verifier)]:
            if not consteq(verifier(user, self.verifier_salt), expected):
                raise AccessError(self.env._('Account authentication changed. Sign in again.'))

    def _event(self, operation, model_name=False, record_ids=False):
        self.ensure_one()
        with internal_audit():
            self.env['devtools.impersonation.event'].sudo().create({
                'grant_id': self.id, 'actor_id': self.actor_id.id, 'target_id': self.target_id.id,
                'operation': operation, 'model_name': model_name,
                'record_ids': ','.join(map(str, record_ids or []))[:4000],
            })
        _logger.info('SUPPORT actor=%s target=%s grant=%s op=%s model=%s ids=%s',
                     self.actor_id.id, self.target_id.id, self.id, operation, model_name, record_ids)

    def _finish(self, state, reason):
        self.ensure_one()
        self.lock_for_update(allow_referencing=True)
        if self.state != 'active':
            return
        with internal_audit():
            self.write({'state': state, 'ended_at': fields.Datetime.now(), 'end_reason': reason})
            self.oca_log_id.sudo().write({'date_end': fields.Datetime.now()})
            self._event(state)

    @api.model
    def _expire_sessions(self):
        for grant in self.sudo().search([('state', '=', 'active'), ('expires_at', '<=', fields.Datetime.now())],
                                       limit=1000):
            grant._finish('revoked', 'Expired')

    def action_revoke(self):
        if request and request.session.get(SESSION_KEY):
            raise AccessError(self.env._('Return to your original account before managing support sessions.'))
        if not self.env.user.has_group('odoo_devtools.group_manager'):
            raise AccessError(self.env._('Only support administrators can revoke sessions.'))
        for grant in self.sudo():
            grant._finish('revoked', 'Revoked by support administrator')
        return True


class SupportEvent(models.Model):
    _name = 'devtools.impersonation.event'
    _description = 'Support Audit Event'
    _order = 'id desc'

    grant_id = fields.Many2one('devtools.impersonation.grant', required=True, ondelete='restrict', index=True)
    actor_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    target_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    operation = fields.Char(required=True)
    model_name = fields.Char()
    record_ids = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        if not INTERNAL.get():
            raise AccessError(self.env._('Support audit can only be written by the server.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(self.env._('Support audit is immutable.'))

    def unlink(self):
        raise AccessError(self.env._('Support audit is immutable.'))


class OcaLog(models.Model):
    # Adapted from OCA impersonate_login/models/impersonate_log.py.
    # Copyright 2024 Akretion. License AGPL-3.0 or later.
    _name = 'devtools.impersonate.log'
    _description = 'Impersonate Logs'

    user_id = fields.Many2one('res.users')
    impersonated_partner_id = fields.Many2one('res.partner', string='Logged as')
    date_start = fields.Datetime(string='Start Date')
    date_end = fields.Datetime(string='End Date')

    @api.model_create_multi
    def create(self, vals_list):
        if not INTERNAL.get():
            raise AccessError(self.env._('Support audit can only be written by the server.'))
        return super().create(vals_list)

    def write(self, vals):
        if not INTERNAL.get():
            raise AccessError(self.env._('Support audit is protected.'))
        return super().write(vals)

    def unlink(self):
        raise AccessError(self.env._('Support audit cannot be deleted.'))
