/** @odoo-module **/

import { cookie } from "@web/core/browser/cookie";
import { DebugMenu } from "@web/core/debug/debug_menu";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { WebClient } from "@web/webclient/webclient";
import { onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";

import {
    isOdooDevToolsChatterDisabled,
    getOdooDevToolsRuntimeInfo,
    isOdooDevToolsEnabled,
    syncOdooDevToolsChatterBodyClass,
    isOdooDevToolsHudCollapsed,
    setOdooDevToolsHudCollapsed,
} from "@odoo_devtools/utils/odoo_devtools_utils";
import {
    odooDevToolsActionMethods,
} from "@odoo_devtools/webclient/webclient_patch_actions";
import {
    ensurePerformanceInterceptor,
    ODOO_DEVTOOLS_RUNTIME_TOKEN_EVENT,
} from "@odoo_devtools/webclient/webclient_patch_perf";
import {
    getOdooDevToolsModeBadgeClass,
    getOdooDevToolsModeLabel,
    getOdooDevToolsValueBadgeClass,
    getOdooDevToolsValueLabel,
    odooDevToolsRuntimeMethods,
} from "@odoo_devtools/webclient/webclient_patch_runtime";
import {
    odooDevToolsViewInfoMethods,
} from "@odoo_devtools/webclient/webclient_patch_view_info";

const RUNTIME_SYNC_POLL_INTERVAL_MS = 4000;

patch(WebClient.prototype, {
    setup() {
        super.setup(...arguments);
        this.dialogService = useService("dialog");
        this.notificationService = useService("notification");
        this.ormService = useService("orm");
        this.odooDevToolsSwitchRef = useRef("odooDevToolsSwitch");
        this.odooDevToolsEnabled = isOdooDevToolsEnabled();
        syncOdooDevToolsChatterBodyClass();
        this._odooDevToolsHudControllerKey = null;
        this._odooDevToolsPendingViewInfo = new Map();
        this.odooDevToolsHud = useState({
            chatterDisabled: isOdooDevToolsChatterDisabled(),
            debugControlsOpen: false,
            hudCollapsed: isOdooDevToolsHudCollapsed(),
            isLoading: false,
            nplusone: 0,
            queryTraceIds: [],
            queries: 0,
            serverTime: 0,
            syncStatus: "live",
            time: 0,
            model: "",
            action: "",
            search: "",
            searchRawArch: "",
            searchViewId: false,
            view: "",
            viewId: false,
            viewRawArch: "",
            viewType: "",
        });
        this._odooDevToolsClientRuntimeToken =
            this.odooDevToolsRuntimeInfo.runtimeToken || "";
        this._odooDevToolsServerRuntimeToken = this._odooDevToolsClientRuntimeToken;
        this._odooDevToolsClientAssetsToken =
            this.odooDevToolsRuntimeInfo.assetsToken || "";
        this._odooDevToolsServerAssetsToken = this._odooDevToolsClientAssetsToken;
        this._odooDevToolsRuntimeSyncInterval = null;
        this._odooDevToolsRuntimeSyncPolling = false;
        this._odooDevToolsHudTimer = null;
        this._odooDevToolsHudTimerStart = 0;
        this._odooDevToolsLastBurstEnd = 0;
        this._odooDevToolsSessionNPlusOneCount = 0;
        this._odooDevToolsSessionTotalQueries = 0;
        this._odooDevToolsSessionTotalDuration = 0;
        this._odooDevToolsSessionQueryTraceIds = [];

        if (!this.env.debug && this.odooDevToolsEnabled) {
            const systrayRegistry = registry.category("systray");
            if (!systrayRegistry.contains("odoo_devtools.debug_menu")) {
                systrayRegistry.add(
                    "odoo_devtools.debug_menu",
                    { Component: DebugMenu },
                    { sequence: 100 },
                );
            }
        }

        if (!this.hudShouldRender) {
            return;
        }

        ensurePerformanceInterceptor();

        this._odooDevToolsOnPerfStart = () => {
            this._odooDevToolsStartHudTimer();
        };
        this._odooDevToolsOnPerf = ({ detail }) => {
            this._odooDevToolsStopHudTimer();
            this._odooDevToolsLastBurstEnd = Date.now();
            if (detail?.sqlQueries !== undefined) {
                this._odooDevToolsSessionTotalQueries += detail.sqlQueries;
            }
            if (detail?.duration !== undefined) {
                this._odooDevToolsSessionTotalDuration += detail.duration;
            }
            if (detail?.nPlusOneCount !== undefined) {
                this._odooDevToolsSessionNPlusOneCount += detail.nPlusOneCount;
            }
            if (Array.isArray(detail?.queryTraceIds)) {
                for (const traceId of detail.queryTraceIds) {
                    if (
                        traceId &&
                        !this._odooDevToolsSessionQueryTraceIds.includes(traceId)
                    ) {
                        this._odooDevToolsSessionQueryTraceIds.push(traceId);
                    }
                }
            }
            this.odooDevToolsHud.nplusone = this._odooDevToolsSessionNPlusOneCount;
            this.odooDevToolsHud.queryTraceIds = this._odooDevToolsSessionQueryTraceIds;
            this.odooDevToolsHud.queries = this._odooDevToolsSessionTotalQueries;
            this.odooDevToolsHud.serverTime =
                this._odooDevToolsSessionTotalDuration;
            // Keep the client-side timer display as the live elapsed value.
        };
        this._odooDevToolsOnUiUpdated = () => {
            syncOdooDevToolsChatterBodyClass();
            this._odooDevToolsRefreshHudControllerInfo();
        };
        this._odooDevToolsOnViewInfo = ({ detail }) => {
            this._odooDevToolsApplyViewInfo(detail);
        };
        this._odooDevToolsOnRuntimeToken = ({ detail }) => {
            this._odooDevToolsApplyRuntimePayload(detail);
        };
        this._odooDevToolsOnWindowPointerDown = ({ target }) => {
            if (!this.odooDevToolsHud.debugControlsOpen) {
                return;
            }
            const debugSwitchElement = this.odooDevToolsSwitchRef.el;
            if (debugSwitchElement && !debugSwitchElement.contains(target)) {
                this.odooDevToolsHud.debugControlsOpen = false;
            }
        };
        this._odooDevToolsOnWindowKeyDown = ({ key }) => {
            if (key === "Escape") {
                this.odooDevToolsHud.debugControlsOpen = false;
            }
        };

        onMounted(() => {
            window.addEventListener(
                "odoo-devtools-perf",
                this._odooDevToolsOnPerf,
            );
            window.addEventListener(
                "odoo-devtools-perf-start",
                this._odooDevToolsOnPerfStart,
            );
            window.addEventListener(
                "mousedown",
                this._odooDevToolsOnWindowPointerDown,
            );
            window.addEventListener("keydown", this._odooDevToolsOnWindowKeyDown);
            window.addEventListener(
                ODOO_DEVTOOLS_RUNTIME_TOKEN_EVENT,
                this._odooDevToolsOnRuntimeToken,
            );
            this.env.bus.addEventListener(
                "ACTION_MANAGER:UI-UPDATED",
                this._odooDevToolsOnUiUpdated,
            );
            this.env.bus.addEventListener(
                "ODOO_DEVTOOLS:VIEW-INFO",
                this._odooDevToolsOnViewInfo,
            );
            this._odooDevToolsApplyRuntimePayload(this.odooDevToolsRuntimeInfo);
            this._odooDevToolsRefreshHudControllerInfo();
            if (this.odooDevToolsRuntimeInfo.pollRuntime) {
                this._odooDevToolsPollRuntimeSync();
                this._odooDevToolsRuntimeSyncInterval = window.setInterval(() => {
                    this._odooDevToolsPollRuntimeSync();
                }, RUNTIME_SYNC_POLL_INTERVAL_MS);
            }
        });

        onWillUnmount(() => {
            window.removeEventListener(
                "odoo-devtools-perf",
                this._odooDevToolsOnPerf,
            );
            window.removeEventListener(
                "odoo-devtools-perf-start",
                this._odooDevToolsOnPerfStart,
            );
            window.removeEventListener(
                "mousedown",
                this._odooDevToolsOnWindowPointerDown,
            );
            window.removeEventListener("keydown", this._odooDevToolsOnWindowKeyDown);
            window.removeEventListener(
                ODOO_DEVTOOLS_RUNTIME_TOKEN_EVENT,
                this._odooDevToolsOnRuntimeToken,
            );
            this.env.bus.removeEventListener(
                "ACTION_MANAGER:UI-UPDATED",
                this._odooDevToolsOnUiUpdated,
            );
            this.env.bus.removeEventListener(
                "ODOO_DEVTOOLS:VIEW-INFO",
                this._odooDevToolsOnViewInfo,
            );
            this._odooDevToolsStopHudTimer();
            if (this._odooDevToolsRuntimeSyncInterval) {
                window.clearInterval(this._odooDevToolsRuntimeSyncInterval);
                this._odooDevToolsRuntimeSyncInterval = null;
            }
        });
    },

    get hudShouldRender() {
        return Boolean(this.odooDevToolsEnabled);
    },

    get odooDevToolsThemeClass() {
        return cookie.get("color_scheme") === "dark"
            ? "o_odoo_devtools_theme_dark"
            : "o_odoo_devtools_theme_light";
    },

    _odooDevToolsStartHudTimer() {
        if (this._odooDevToolsHudTimer) {
            // Already tracking a burst, don't restart or reset.
            return;
        }

        const now = Date.now();
        const isRecent = now - this._odooDevToolsLastBurstEnd < 1500;

        this.odooDevToolsHud.isLoading = true;

        if (!isRecent) {
            this._odooDevToolsSessionTotalQueries = 0;
            this._odooDevToolsSessionTotalDuration = 0;
            this._odooDevToolsSessionNPlusOneCount = 0;
            this._odooDevToolsSessionQueryTraceIds = [];
            this.odooDevToolsHud.queries = 0;
            this.odooDevToolsHud.nplusone = 0;
            this.odooDevToolsHud.queryTraceIds = [];
            this.odooDevToolsHud.serverTime = 0;
            this.odooDevToolsHud.time = 0;
            this._odooDevToolsHudTimerStart = now;
        } else {
            this.odooDevToolsHud.queries = this._odooDevToolsSessionTotalQueries;
            this._odooDevToolsHudTimerStart = now - this.odooDevToolsHud.time;
        }

        this._odooDevToolsHudTimer = window.setInterval(() => {
            this.odooDevToolsHud.time = Math.round(
                Date.now() - this._odooDevToolsHudTimerStart,
            );
        }, 30);
    },

    _odooDevToolsStopHudTimer() {
        if (this._odooDevToolsHudTimer) {
            window.clearInterval(this._odooDevToolsHudTimer);
            this._odooDevToolsHudTimer = null;
        }
        this.odooDevToolsHud.isLoading = false;
    },

    get odooDevToolsRuntimeInfo() {
        return getOdooDevToolsRuntimeInfo();
    },

    get odooDevToolsCurrentDebugValue() {
        return this.odooDevToolsRuntimeInfo.currentDebug || "";
    },

    get odooDevToolsDebugLabel() {
        return getOdooDevToolsValueLabel(this.odooDevToolsCurrentDebugValue);
    },

    get odooDevToolsDebugBadgeClass() {
        return getOdooDevToolsValueBadgeClass(
            this.odooDevToolsCurrentDebugValue,
        );
    },

    get odooDevToolsDevModeLabel() {
        return getOdooDevToolsModeLabel(this.odooDevToolsRuntimeInfo.devMode);
    },

    get odooDevToolsDevBadgeClass() {
        return getOdooDevToolsModeBadgeClass(
            this.odooDevToolsRuntimeInfo.devMode,
        );
    },

    get odooDevToolsSyncLabel() {
        return this.odooDevToolsHud.syncStatus === "reload"
            ? "RELOAD"
            : "LIVE";
    },

    get odooDevToolsSyncBadgeClass() {
        return this.odooDevToolsHud.syncStatus === "reload"
            ? "o_odoo_devtools_badge--warning"
            : "o_odoo_devtools_badge--success";
    },

    get odooDevToolsSyncDotClass() {
        return this.odooDevToolsHud.syncStatus === "reload"
            ? "o_odoo_devtools_sync_dot--reload"
            : "o_odoo_devtools_sync_dot--live";
    },

    get odooDevToolsSyncTitle() {
        if (this.odooDevToolsHud.syncStatus === "reload") {
            return "New backend runtime or assets source is ready. Reload this tab to apply the latest Python/XML/assets state.";
        }
        return "This tab is synced with the current backend runtime.";
    },

    get odooDevToolsChatterDisabled() {
        return this.odooDevToolsHud.chatterDisabled;
    },

    get odooDevToolsChatterLabel() {
        return this.odooDevToolsChatterDisabled ? "Off" : "On";
    },

    get odooDevToolsChatterIconClass() {
        return this.odooDevToolsChatterDisabled
            ? "fa fa-eye-slash"
            : "fa fa-comments-o";
    },

    get odooDevToolsChatterChipClass() {
        return this.odooDevToolsChatterDisabled
            ? "o_odoo_devtools_chip--chatter-off"
            : "o_odoo_devtools_chip--chatter-on";
    },

    get odooDevToolsChatterTitle() {
        return this.odooDevToolsChatterDisabled
            ? "Chatter auto-load is disabled for the next form views opened in this tab. The current view is not reloaded."
            : "Chatter auto-load is enabled for the next form views opened in this tab. The current view is not reloaded.";
    },

    get odooDevToolsHudTimeClass() {
        const time = this.odooDevToolsHud.time;
        let colorClass = "text-success";
        if (time >= 3000) {
            colorClass = "text-danger fw-bold";
        } else if (time >= 1500) {
            colorClass = "text-warning";
        }
        return `font-monospace ${colorClass}`;
    },

    get odooDevToolsHudServerTimeClass() {
        const time = this.odooDevToolsHud.serverTime;
        let colorClass = "text-success";
        if (time >= 1000) {
            colorClass = "text-danger fw-bold";
        } else if (time >= 500) {
            colorClass = "text-warning";
        }
        return `font-monospace ${colorClass}`;
    },

    isOdooDevToolsModeActive(debugValue) {
        return this.odooDevToolsCurrentDebugValue === debugValue;
    },

    toggleOdooDevToolsControls() {
        this.odooDevToolsHud.debugControlsOpen =
            !this.odooDevToolsHud.debugControlsOpen;
    },

    toggleOdooDevToolsHudCollapsed() {
        this.odooDevToolsHud.hudCollapsed = !this.odooDevToolsHud.hudCollapsed;
        setOdooDevToolsHudCollapsed(this.odooDevToolsHud.hudCollapsed);
        if (this.odooDevToolsHud.hudCollapsed) {
            this.odooDevToolsHud.debugControlsOpen = false;
        }
    },

    ...odooDevToolsRuntimeMethods,
    ...odooDevToolsViewInfoMethods,
    ...odooDevToolsActionMethods,
});
