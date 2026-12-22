/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { rpc } from "@web/core/network/rpc";
import { session } from "@web/session";

let payloadPromise;
const DEFAULT_SWITCH_REDIRECT = "/odoo";
const ODOO_DEVTOOLS_DISABLE_CHATTER_STORAGE_KEY =
    "odoo_devtools.disable_chatter";
const ODOO_DEVTOOLS_HUD_COLLAPSED_STORAGE_KEY =
    "odoo_devtools.hud_collapsed";
const ODOO_DEVTOOLS_CHATTER_DISABLED_BODY_CLASS =
    "o_odoo_devtools_chatter_disabled";

export function getOdooDevToolsSessionInfo() {
    return session.odoo_devtools || {};
}

export function isOdooDevToolsEnabled() {
    return Boolean(getOdooDevToolsSessionInfo().enabled);
}

export function getOdooDevToolsRuntimeInfo() {
    const sessionInfo = getOdooDevToolsSessionInfo();
    return {
        assetsToken: sessionInfo.assets_token || "",
        currentDebug: window.odoo?.debug || sessionInfo.current_debug || "",
        devMode: Array.isArray(sessionInfo.dev_mode) ? sessionInfo.dev_mode : [],
        bootPid: sessionInfo.boot_pid || false,
        bootStartedAt: sessionInfo.boot_started_at || "",
        bootStartedLabel: sessionInfo.boot_started_label || "",
        runtimeToken: sessionInfo.runtime_token || "",
        pollRuntime: sessionInfo.poll_runtime !== false,
    };
}

export function isOdooDevToolsChatterDisabled() {
    return (
        isOdooDevToolsEnabled() &&
        browser.localStorage.getItem(
            ODOO_DEVTOOLS_DISABLE_CHATTER_STORAGE_KEY,
        ) === "1"
    );
}

export function syncOdooDevToolsChatterBodyClass() {
    document.body?.classList.toggle(
        ODOO_DEVTOOLS_CHATTER_DISABLED_BODY_CLASS,
        isOdooDevToolsChatterDisabled(),
    );
}

export function setOdooDevToolsChatterDisabled(disabled) {
    if (disabled) {
        browser.localStorage.setItem(
            ODOO_DEVTOOLS_DISABLE_CHATTER_STORAGE_KEY,
            "1",
        );
    } else {
        browser.localStorage.removeItem(
            ODOO_DEVTOOLS_DISABLE_CHATTER_STORAGE_KEY,
        );
    }
}

export function isOdooDevToolsHudCollapsed() {
    return (
        isOdooDevToolsEnabled() &&
        browser.localStorage.getItem(
            ODOO_DEVTOOLS_HUD_COLLAPSED_STORAGE_KEY,
        ) === "1"
    );
}

export function setOdooDevToolsHudCollapsed(collapsed) {
    if (collapsed) {
        browser.localStorage.setItem(
            ODOO_DEVTOOLS_HUD_COLLAPSED_STORAGE_KEY,
            "1",
        );
    } else {
        browser.localStorage.removeItem(
            ODOO_DEVTOOLS_HUD_COLLAPSED_STORAGE_KEY,
        );
    }
}

export async function getOdooDevToolsPayload(force = false) {
    if (!isOdooDevToolsEnabled()) {
        return { enabled: false, internal_users: [], portal_users: [], snapshot: {} };
    }
    if (!payloadPromise || force) {
        payloadPromise = rpc("/odoo_devtools/payload");
    }
    return payloadPromise;
}

export function switchToDebugUser(userId, redirect = DEFAULT_SWITCH_REDIRECT) {
    const params = new URLSearchParams({
        user_id: `${userId}`,
        redirect,
    });
    params.set("csrf_token", odoo.csrf_token);
    const form = document.createElement("form");
    form.method = "post";
    form.action = "/odoo_devtools/switch";
    for (const [name, value] of params) {
        const input = document.createElement("input");
        Object.assign(input, { type: "hidden", name, value });
        form.append(input);
    }
    document.body.append(form);
    form.submit();
    form.remove();
}
