"""Scope determines eligible targets; business ACLs remain the target's ACLs."""
from odoo import api, models, SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request

from ..config import database_matches, mode
from .grant import BOOTSTRAP_USER, SESSION_KEY


class Users(models.Model):
    _inherit = 'res.users'

    def _on_webclient_bootstrap(self):
        if not request or not request.session.get(SESSION_KEY):
            return super()._on_webclient_bootstrap()
        self.env['devtools.impersonation.grant']._from_session(request.session)
        token = BOOTSTRAP_USER.set(request.session.uid)
        try:
            return super()._on_webclient_bootstrap()
        finally:
            BOOTSTRAP_USER.reset(token)

    def _is_devtools_operator(self):
        self.ensure_one()
        return bool(self._devtools_scopes())

    @api.model
    def _devtools_can_manage_permissions(self):
        user = self.env.user.with_user(self.env.uid).sudo(False)
        return any(user.has_group(group) for group in (
            'base.group_system', 'base.group_erp_manager', 'odoo_devtools.group_manager'))

    def _devtools_support_enabled(self):
        # Defer to an installed support provider, including during upgrades.
        if "impersonate.log" in self.env:
            return False
        service = self.env["odoo.devtools.login.service"]
        return service._is_enabled() and database_matches(self.env) and (
            mode() == "staging" or service._is_available()
        )

    def _devtools_scopes(self):
        self.ensure_one()
        if not self.active or not self._is_internal() or not self._devtools_support_enabled():
            return set()
        user = self.with_user(self).sudo(False)
        scopes = {scope for scope in ('portal', 'internal', 'all')
                  if user.has_group('odoo_devtools.group_' + scope)}
        # A conflicting configuration must fail closed, never silently widen access.
        if len(scopes) != 1:
            return set()
        return {'portal', 'internal'} if scopes == {'all'} else scopes

    @api.constrains('group_ids')
    def _devtools_check_scope_configuration(self):
        refs = [self.env.ref('odoo_devtools.group_' + scope, raise_if_not_found=False)
                for scope in ('portal', 'internal', 'all')]
        ids = {group.id for group in refs if group}
        for user in self:
            if len(set(user.all_group_ids.ids) & ids) > 1:
                raise ValidationError(self.env._('Select only one switch scope: Portal, Internal, or All.'))

    def _devtools_check_target(self, target):
        self.ensure_one()
        scopes = self._devtools_scopes()
        if not scopes:
            raise AccessError(self.env._('You do not have permission to switch accounts.'))
        target.ensure_one()
        target = target.sudo()
        target_user = target.with_user(target).sudo(False)
        protected = ['base.group_system', 'base.group_erp_manager', 'odoo_devtools.group_manager']
        if (target.id in (SUPERUSER_ID, self.id) or not target.active or target._is_public()
                or any(target_user.has_group(group) for group in protected)
                or target._devtools_scopes()
                or not set(target.company_ids.ids).issubset(self.sudo().company_ids.ids)):
            raise AccessError(self.env._('This account is inactive, protected, or not eligible for support.'))
        scope = 'internal' if target._is_internal() else 'portal' if target_user.has_group('base.group_portal') else None
        if scope == 'internal' and not target.all_group_ids <= self.sudo().all_group_ids:
            raise AccessError(self.env._('The target has permissions outside your support scope.'))
        if scope not in scopes:
            raise AccessError(self.env._('The target account is outside your switch permissions.'))
        return True

    @api.model
    def action_devtools_impersonate_login(self):
        if not request or not request.session.uid or request.session.get(SESSION_KEY):
            raise AccessError(self.env._('Sign in with your original support account.'))
        if not self.env.user._devtools_scopes():
            raise AccessError(self.env._('You do not have permission to switch accounts.'))
        return {'type': 'ir.actions.client', 'tag': 'devtools_support_switch'}

    def devtools_impersonate_login(self):
        self.ensure_one()
        self.env.user._devtools_check_target(self)
        action = self.action_devtools_impersonate_login()
        action['params'] = {'target_id': self.id}
        return action

    @api.model
    def devtools_back_to_origin_login(self):
        if not request or not request.session.get(SESSION_KEY):
            raise AccessError(self.env._('No support session is active.'))
        return {'type': 'ir.actions.client', 'tag': 'devtools_support_return'}

    def write(self, vals):
        if 'group_ids' in vals and self.env.uid != SUPERUSER_ID:
            support_ids = self.env['res.groups'].sudo().search([
                ('privilege_id', 'in', [self.env.ref('odoo_devtools.privilege_support').id,
                                       self.env.ref('odoo_devtools.privilege_management').id])]).ids
            current = {u.id: set(u.group_ids.ids) & set(support_ids) for u in self.sudo()}
            allowed = self._devtools_can_manage_permissions()
            # Check after ORM has interpreted all Command forms; raising rolls back the update.
            result = super().write(vals)
            changed = any(current[u.id] != (set(u.group_ids.ids) & set(support_ids)) for u in self.sudo())
            if changed and not allowed:
                raise AccessError(self.env._('Only Odoo or support administrators may change switch permissions.'))
            return result
        return super().write(vals)


class Groups(models.Model):
    _inherit = 'res.groups'

    def write(self, vals):
        support_privilege = self.env.ref('odoo_devtools.privilege_support', raise_if_not_found=False)
        management = self.env.ref('odoo_devtools.privilege_management', raise_if_not_found=False)
        if (support_privilege and self.env.uid != SUPERUSER_ID
                and any(g.privilege_id in (support_privilege | management) for g in self.sudo())
                and not self.env['res.users']._devtools_can_manage_permissions()):
            raise AccessError(self.env._('Only Odoo or support administrators may modify switch groups.'))
        return super().write(vals)
