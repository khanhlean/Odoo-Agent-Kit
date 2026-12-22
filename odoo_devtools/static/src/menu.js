/** @odoo-module **/
import { registry } from '@web/core/registry';
import { session } from '@web/session';
import { user } from '@web/core/user';
import { browser } from '@web/core/browser/browser';
import { _t } from '@web/core/l10n/translation';
import { openSupportDialog, returnToOriginalAccount } from './support_dialog';

const menu = registry.category('user_menuitems');
menu.add('devtools_impersonate_login', (env) => ({
    type: 'item', id: 'devtools_impersonate_login', description: _t('Switch Account for Support'),
    hide: !!session.devtools_from_uid || !session.is_devtools_operator,
    callback: () => openSupportDialog(env), sequence: 55,
}), { force: true });
menu.add('devtools_impersonate_back', () => ({
    type: 'item', id: 'devtools_impersonate_back', description: _t('Return to Original Account'),
    hide: !session.devtools_from_uid,
    callback: () => returnToOriginalAccount(), sequence: 56,
}), { force: true });

registry.category('services').add('devtools_support_banner', {
    dependencies: ['localization'],
    start() {
        const identityKey = `devtools_support_identity:${session.db}`;
        // Cookie identity is shared across tabs. Reload stale backend tabs after a transition.
        browser.addEventListener('storage', (event) => {
            if (event.key === identityKey && event.newValue) {
                try {
                    if (JSON.parse(event.newValue).uid !== user.userId) { browser.location.reload(); }
                } catch { /* Storage is advisory; server authorization is authoritative. */ }
            }
        });
        try {
            browser.localStorage.setItem(identityKey, JSON.stringify({ uid: user.userId, time: Date.now() }));
        } catch { /* Browsers may disable local storage. */ }
        if (!session.devtools_support) { return; }
        const banner = document.createElement('div');
        banner.className = 'alert alert-warning m-0 py-2 text-center';
        banner.style.cssText = 'position:fixed;bottom:0;left:0;right:0;z-index:1100';
        const text = document.createElement('span');
        text.textContent = `${session.devtools_support.actor} → ${session.devtools_support.target}. `;
        const link = document.createElement('a');
        link.href = '#';
        link.addEventListener('click', (event) => {
            event.preventDefault();
            void returnToOriginalAccount(); // Odoo's global handler reports failures.
        });
        link.textContent = _t('Return to Original Account');
        banner.append(text, link);
        document.body.append(banner);
    },
});
