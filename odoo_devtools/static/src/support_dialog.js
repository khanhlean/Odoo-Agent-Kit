/** @odoo-module **/
import { Component, useRef, useState, xml } from '@odoo/owl';
import { Dialog } from '@web/core/dialog/dialog';
import { rpc } from '@web/core/network/rpc';
import { browser } from '@web/core/browser/browser';
import { registry } from '@web/core/registry';
import { _t } from '@web/core/l10n/translation';
import { useDebounced } from '@web/core/utils/timing';

async function transition(path, values) {
    const response = await browser.fetch(path, {
        method: 'POST', credentials: 'same-origin',
        headers: { Accept: 'application/json' }, body: new URLSearchParams(values),
    });
    if (!response.ok) {
        throw new Error(_t('Unable to switch accounts. Refresh the account list or check your switch permissions.'));
    }
    const result = await response.json();
    browser.location.assign(result.redirect);
}

let returning = false;
export async function returnToOriginalAccount() {
    if (returning) { return; }
    returning = true;
    try {
        const options = await rpc('/odoo_devtools/impersonation/return_options');
        await transition('/odoo_devtools/impersonation/stop', { csrf_token: options.csrf_token });
    } catch (error) {
        returning = false;
        throw error;
    }
}

export class SupportSwitchDialog extends Component {
    static components = { Dialog };
    static props = { close: Function, options: Object, targetId: { type: Number, optional: true } };
    static template = xml`
        <Dialog title="title" size="'md'">
            <form t-ref="form" autocomplete="off" t-on-submit.prevent="switchAccount">
                <div t-if="state.error" class="alert alert-danger" role="alert" t-out="state.error"/>
                <label class="form-label" for="devtools_support_search">Search name or login</label>
                <input id="devtools_support_search" class="form-control mb-3" t-on-input="searchTargets" autofocus="autofocus"/>
                <input type="hidden" name="target_id" t-att-value="state.targetId"/>
                <div class="list-group overflow-auto mb-3" style="max-height: 280px" role="listbox" aria-label="Account">
                    <button t-foreach="state.targets" t-as="target" t-key="target.id" type="button"
                            class="list-group-item list-group-item-action text-start" role="option"
                            t-att-class="{ active: this.isSelected(target.id) }"
                            t-att-aria-selected="this.isSelected(target.id) ? 'true' : 'false'"
                            t-att-data-target-id="target.id" t-att-disabled="state.pending"
                            t-on-click="() => this.selectTarget(target.id)">
                        <strong class="d-block" t-out="target.name"/>
                        <span class="small" t-out="target.login"/>
                    </button>
                    <div t-if="!state.targets.length" class="list-group-item text-muted">No matching accounts.</div>
                </div>
                <p class="text-muted mb-0">Save your changes before switching. This changes the account in all tabs.</p>
            </form>
            <t t-set-slot="footer">
                <button class="btn btn-primary" t-att-disabled="state.pending" t-on-click="switchAccount">Switch Account</button>
                <button class="btn btn-secondary" t-att-disabled="state.pending" t-on-click="props.close">Cancel</button>
            </t>
        </Dialog>`;

    setup() {
        this.title = _t('Switch Account');
        this.form = useRef('form');
        this.searchSequence = 0;
        this.searchTargets = useDebounced(this.searchTargets, 200);
        this.state = useState({ targets: this.props.options.targets,
            targetId: this.props.targetId ? String(this.props.targetId) : '', pending: false, error: '' });
    }

    async searchTargets(event) {
        const sequence = ++this.searchSequence;
        try {
            const options = await rpc('/odoo_devtools/impersonation/options', { search: event.target.value });
            if (sequence === this.searchSequence) {
                this.state.targets = options.targets;
                if (!options.targets.some(target => String(target.id) === this.state.targetId)) {
                    this.state.targetId = '';
                }
            }
        } catch (error) {
            this.state.error = error.message;
        }
    }

    selectTarget(id) {
        this.state.targetId = String(id);
        this.state.error = '';
    }

    isSelected(id) {
        return this.state.targetId === String(id);
    }

    async switchAccount() {
        if (!this.state.targetId) {
            this.state.error = _t('Select an account before switching.');
            return;
        }
        if (this.state.pending || !this.form.el.reportValidity()) { return; }
        this.state.pending = true;
        this.state.error = '';
        try {
            const values = Object.fromEntries(new FormData(this.form.el));
            values.target_id = this.state.targetId;
            values.csrf_token = this.props.options.csrf_token;
            await transition('/odoo_devtools/impersonation/start', values);
        } catch (error) {
            this.state.error = error.message;
            this.state.pending = false;
        }
    }
}

export async function openSupportDialog(env, targetId) {
    const options = await rpc('/odoo_devtools/impersonation/options');
    env.services.dialog.add(SupportSwitchDialog, { options, targetId });
}

registry.category('actions').add('devtools_support_switch', (env, action) => openSupportDialog(env, action.params?.target_id));
registry.category('actions').add('devtools_support_return', () => returnToOriginalAccount());
