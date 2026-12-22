/** @odoo-module **/

import { rpc } from "@web/core/network/rpc";

export function getOdooDevToolsValueLabel(debugValue) {
    return debugValue || "off";
}

export function getOdooDevToolsValueBadgeClass(debugValue) {
    if (debugValue?.includes("tests")) {
        return "o_odoo_devtools_badge--danger";
    }
    if (debugValue?.includes("assets")) {
        return "o_odoo_devtools_badge--warning";
    }
    if (debugValue) {
        return "o_odoo_devtools_badge--info";
    }
    return "o_odoo_devtools_badge--muted";
}

function getOdooDevToolsModeList(devMode) {
    return [...new Set(Array.isArray(devMode) ? devMode : [])].filter(Boolean);
}

export function getOdooDevToolsModeLabel(devMode) {
    const modes = getOdooDevToolsModeList(devMode);
    return modes.length ? modes.join("+") : "none";
}

export function getOdooDevToolsModeBadgeClass(devMode) {
    const modes = getOdooDevToolsModeList(devMode);
    if (modes.includes("reload")) {
        return "o_odoo_devtools_badge--success";
    }
    if (modes.length) {
        return "o_odoo_devtools_badge--info";
    }
    return "o_odoo_devtools_badge--muted";
}

export const odooDevToolsRuntimeMethods = {
    _odooDevToolsRefreshSyncStatus() {
        const runtimeChanged =
            Boolean(this._odooDevToolsServerRuntimeToken) &&
            this._odooDevToolsServerRuntimeToken !== this._odooDevToolsClientRuntimeToken;
        const assetsChanged =
            this.odooDevToolsCurrentDebugValue.includes("assets") &&
            Boolean(this._odooDevToolsServerAssetsToken) &&
            this._odooDevToolsServerAssetsToken !== this._odooDevToolsClientAssetsToken;

        this.odooDevToolsHud.syncStatus =
            runtimeChanged || assetsChanged ? "reload" : "live";
    },

    _odooDevToolsApplyRuntimePayload(runtimePayload) {
        if (!runtimePayload) {
            return;
        }
        if (runtimePayload.runtimeToken || runtimePayload.runtime_token) {
            this._odooDevToolsServerRuntimeToken =
                runtimePayload.runtimeToken || runtimePayload.runtime_token;
        }
        if (runtimePayload.assetsToken || runtimePayload.assets_token) {
            this._odooDevToolsServerAssetsToken =
                runtimePayload.assetsToken || runtimePayload.assets_token;
        }
        this._odooDevToolsRefreshSyncStatus();
    },

    async _odooDevToolsPollRuntimeSync() {
        if (this._odooDevToolsRuntimeSyncPolling) {
            return;
        }
        this._odooDevToolsRuntimeSyncPolling = true;
        try {
            const runtimePayload = await rpc("/odoo_devtools/runtime", {});
            this._odooDevToolsApplyRuntimePayload(runtimePayload);
        } catch {
            // Ignore transient polling failures while the backend is restarting.
        } finally {
            this._odooDevToolsRuntimeSyncPolling = false;
        }
    },
};
