/** @odoo-module **/

import "@mail/chatter/web/form_renderer";

import { patch } from "@web/core/utils/patch";
import { FormRenderer } from "@web/views/form/form_renderer";

import {
    isOdooDevToolsChatterDisabled,
    isOdooDevToolsEnabled,
} from "@odoo_devtools/utils/odoo_devtools_utils";

patch(FormRenderer.prototype, {
    mailLayout() {
        const layout = super.mailLayout ? super.mailLayout(...arguments) : "NONE";
        if (!isOdooDevToolsEnabled() || !isOdooDevToolsChatterDisabled()) {
            return layout;
        }
        return "NONE";
    },
});
