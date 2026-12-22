"""Audit separately without changing create_uid, write_uid or mail authors."""
from odoo import api, models
from odoo.exceptions import AccessError
from odoo.http import request

from .grant import BOOTSTRAP_USER, INTERNAL, SESSION_KEY

SECURITY_MODELS = {
    'res.users', 'res.groups', 'res.groups.privilege', 'ir.model.access', 'ir.rule', 'ir.config_parameter',
    'ir.module.module', 'ir.module.category', 'ir.model', 'ir.model.fields', 'ir.ui.view', 'ir.actions.server',
    'ir.cron', 'auth.api.key', 'res.users.apikeys', 'auth_totp.device', 'auth.passkey.key',
    'res.users.deletion', 'res.users.identitycheck',
}


class Base(models.AbstractModel):
    _inherit = 'base'

    def _devtools_mutation_grant(self, values=None):
        if not request or INTERNAL.get() or not request.session.get(SESSION_KEY):
            return None
        grant = self.env['devtools.impersonation.grant']._from_session(request.session)
        # Serialize support mutations with return/revoke; a concurrent transition fails closed.
        grant.lock_for_update(allow_referencing=True)
        grant._validate(request.session)
        if self._name == 'res.partner' and grant.target_id.partner_id.id in self.ids:
            raise AccessError(self.env._('The supported account profile is protected during a support session.'))
        if self._name in SECURITY_MODELS or self._name.startswith(
                ('devtools.impersonation.', 'auth_', 'auth.', 'res.users.apikeys')):
            # OdooBot initializes an employee's onboarding state on first boot.
            # Only this server-owned bootstrap, exact target and exact value qualify.
            onboarding = (self._name == 'res.users' and self.env.su
                          and self.ids == [request.session.uid]
                          and BOOTSTRAP_USER.get() == request.session.uid
                          and values == {'odoobot_state': 'onboarding_emoji'})
            if not onboarding:
                raise AccessError(self.env._('Security configuration cannot be changed during a support session.'))
        return grant

    @api.model_create_multi
    def create(self, vals_list):
        grant = self._devtools_mutation_grant()
        records = super().create(vals_list)
        if grant and not self._transient and not self._abstract:
            grant._event('create', self._name, records.ids)
        return records

    def write(self, vals):
        grant = self._devtools_mutation_grant(vals)
        result = super().write(vals)
        if grant and not self._transient and not self._abstract:
            grant._event('write', self._name, self.ids)
        return result

    def unlink(self):
        grant = self._devtools_mutation_grant()
        ids = self.ids
        result = super().unlink()
        if grant and not self._transient and not self._abstract:
            grant._event('unlink', self._name, ids)
        return result
