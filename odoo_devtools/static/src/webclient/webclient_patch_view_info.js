/** @odoo-module **/

import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";

const viewInfoCache = new Map();
let odooDevToolsAccessRightsPromise;

async function getViewTechnicalInfo(viewId) {
    if (!viewId) {
        return null;
    }
    if (!viewInfoCache.has(viewId)) {
        viewInfoCache.set(
            viewId,
            rpc("/odoo_devtools/view_info", { view_id: viewId }).catch(
                () => null,
            ),
        );
    }
    return viewInfoCache.get(viewId);
}

async function getOdooDevToolsAccessRights() {
    if (!odooDevToolsAccessRightsPromise) {
        odooDevToolsAccessRightsPromise = Promise.all([
            user.checkAccessRight("ir.ui.view", "write"),
        ]).then(([canEditView]) => ({ canEditView }));
    }
    return odooDevToolsAccessRightsPromise;
}

export const odooDevToolsViewInfoMethods = {
    _odooDevToolsResetHudViewInfo(viewType = "") {
        this.odooDevToolsHud.viewType = viewType;
        this.odooDevToolsHud.viewId = false;
        this.odooDevToolsHud.viewRawArch = "";
        this.odooDevToolsHud.view = viewType || "";
        this.odooDevToolsHud.searchViewId = false;
        this.odooDevToolsHud.searchRawArch = "";
        this.odooDevToolsHud.search = "";

        // Force reset session metrics when the view/action context definitively changes
        this._odooDevToolsLastBurstEnd = 0;
        this._odooDevToolsSessionNPlusOneCount = 0;
        this._odooDevToolsSessionTotalQueries = 0;
        this._odooDevToolsSessionTotalDuration = 0;
        this._odooDevToolsSessionQueryTraceIds = [];
        this.odooDevToolsHud.nplusone = 0;
        this.odooDevToolsHud.queryTraceIds = [];
        this.odooDevToolsHud.queries = 0;
        this.odooDevToolsHud.serverTime = 0;
        this.odooDevToolsHud.time = 0;
    },

    _odooDevToolsGetControllerKey(controller) {
        if (!controller) {
            return null;
        }
        return (
            controller.jsId ||
            [
                controller?.action?.id || "action",
                controller?.props?.resModel || "",
                controller?.props?.type || controller?.view?.type || "",
            ].join(":")
        );
    },

    _odooDevToolsGetViewInfoKey(actionId, resModel, viewType) {
        return [actionId || "action", resModel || "", viewType || ""].join(":");
    },

    _odooDevToolsGetDetailViewInfoKey(detail) {
        return this._odooDevToolsGetViewInfoKey(
            detail?.actionId,
            detail?.resModel,
            detail?.viewType,
        );
    },

    _odooDevToolsGetControllerViewInfoKey(controller) {
        return this._odooDevToolsGetViewInfoKey(
            controller?.action?.id,
            controller?.props?.resModel,
            controller?.props?.type || controller?.view?.type || "",
        );
    },

    _odooDevToolsHydrateControllerViewInfo(controller) {
        if (!controller) {
            return null;
        }
        const detail = this._odooDevToolsPendingViewInfo.get(
            this._odooDevToolsGetControllerViewInfoKey(controller),
        );
        if (!detail) {
            return null;
        }
        controller.odooDevToolsViewComponent =
            detail.component || controller.odooDevToolsViewComponent;
        controller.odooDevToolsViewId = detail.viewId || false;
        controller.odooDevToolsRawArch = detail.rawArch || "";
        controller.odooDevToolsSearchViewId = detail.searchViewId || false;
        controller.odooDevToolsSearchRawArch = detail.searchRawArch || "";
        return detail;
    },

    _odooDevToolsMatchesCurrentController(detail) {
        const controller = this.actionService.currentController;
        const currentActionId = controller?.action?.id || false;
        const currentViewType =
            controller?.props?.type || controller?.view?.type || "";
        const currentResModel = controller?.props?.resModel || "";

        return (
            (!detail.actionId || detail.actionId === currentActionId) &&
            detail.viewType === currentViewType &&
            detail.resModel === currentResModel
        );
    },

    _odooDevToolsGetControllerDebugInfo(controller, viewType) {
        const actionViews = controller?.action?.views || [];
        const findActionViewId = (type) =>
            actionViews.find((view) => view[1] === type)?.[0] || false;

        return {
            searchRawArch: controller?.odooDevToolsSearchRawArch || "",
            searchViewId:
                controller?.odooDevToolsSearchViewId ||
                findActionViewId("search"),
            viewId:
                controller?.odooDevToolsViewId || findActionViewId(viewType),
            viewRawArch: controller?.odooDevToolsRawArch || "",
        };
    },

    async _odooDevToolsGetCoreDebugItemMap() {
        const controller = this.actionService.currentController;
        const debugRegistry = registry.category("debug");
        const accessRights = await getOdooDevToolsAccessRights();
        const items = new Map();

        if (controller?.action) {
            for (const [key, factory] of debugRegistry
                .category("action")
                .getEntries()) {
                const item = factory({
                    accessRights,
                    action: controller.action,
                    env: this.env,
                });
                if (item) {
                    items.set(key, item);
                }
            }
        }

        const component = controller?.odooDevToolsViewComponent;
        if (component) {
            for (const [key, factory] of debugRegistry
                .category("view")
                .getEntries()) {
                const item = factory({
                    accessRights,
                    component,
                    env: component.env,
                });
                if (item) {
                    items.set(key, item);
                }
            }
        }

        return items;
    },

    async _odooDevToolsApplyDebugViewTarget(target, detail) {
        const controllerKey = this._odooDevToolsGetControllerKey(
            this.actionService.currentController,
        );
        if (!detail?.viewId || !this._odooDevToolsMatchesCurrentController(detail)) {
            return;
        }

        const labelField = target === "search" ? "search" : "view";
        const idField = target === "search" ? "searchViewId" : "viewId";
        const rawArchField =
            target === "search" ? "searchRawArch" : "viewRawArch";

        this.odooDevToolsHud[idField] = detail.viewId;
        this.odooDevToolsHud[rawArchField] = detail.rawArch || "";
        this.odooDevToolsHud[labelField] = `#${detail.viewId}`;

        const viewInfo = await getViewTechnicalInfo(detail.viewId);
        if (
            !this._odooDevToolsMatchesCurrentController(detail) ||
            controllerKey !==
                this._odooDevToolsGetControllerKey(
                    this.actionService.currentController,
                )
        ) {
            return;
        }

        this.odooDevToolsHud[labelField] =
            viewInfo?.label ||
            viewInfo?.xml_id ||
            viewInfo?.key ||
            `#${detail.viewId}`;
    },

    _odooDevToolsRefreshHudControllerInfo() {
        const controller = this.actionService.currentController;
        const action = controller?.action || {};
        const viewType =
            controller?.props?.type || controller?.view?.type || "";
        const controllerKey = this._odooDevToolsGetControllerKey(controller);

        this.odooDevToolsHud.action =
            controller?.config?.actionXmlId ||
            action.path ||
            action.tag ||
            (action.id ? `#${action.id}` : "");

        if (!controller || action.type !== "ir.actions.act_window") {
            this._odooDevToolsHudControllerKey = null;
            this.odooDevToolsHud.model = "";
            this._odooDevToolsResetHudViewInfo();
            return;
        }

        this.odooDevToolsHud.model = controller?.props?.resModel || "";
        const controllerChanged = controllerKey !== this._odooDevToolsHudControllerKey;
        this._odooDevToolsHudControllerKey = controllerKey;
        this._odooDevToolsHydrateControllerViewInfo(controller);

        if (controllerChanged) {
            this._odooDevToolsResetHudViewInfo(viewType);
        } else {
            this.odooDevToolsHud.viewType = viewType;
        }

        const debugInfo = this._odooDevToolsGetControllerDebugInfo(
            controller,
            viewType,
        );
        const detailBase = {
            actionId: controller.action?.id || false,
            resModel: controller?.props?.resModel || "",
            viewType,
        };

        if (debugInfo.viewId) {
            // getViewTechnicalInfo() handles RPC failures.
            void this._odooDevToolsApplyDebugViewTarget("view", {
                ...detailBase,
                rawArch: debugInfo.viewRawArch,
                viewId: debugInfo.viewId,
            });
        }

        if (debugInfo.searchViewId) {
            void this._odooDevToolsApplyDebugViewTarget("search", {
                ...detailBase,
                rawArch: debugInfo.searchRawArch,
                viewId: debugInfo.searchViewId,
            });
        }
    },

    async _odooDevToolsApplyViewInfo(detail) {
        if (!detail) {
            return;
        }

        this._odooDevToolsPendingViewInfo.set(
            this._odooDevToolsGetDetailViewInfoKey(detail),
            detail,
        );

        const controller = this.actionService.currentController;
        if (!controller || !this._odooDevToolsMatchesCurrentController(detail)) {
            return;
        }

        this._odooDevToolsHudControllerKey = this._odooDevToolsGetControllerKey(controller);
        this._odooDevToolsHydrateControllerViewInfo(controller);

        await this._odooDevToolsApplyDebugViewTarget("view", detail);

        if (detail?.searchViewId) {
            await this._odooDevToolsApplyDebugViewTarget("search", {
                actionId: detail.actionId,
                rawArch: detail.searchRawArch || "",
                resModel: detail.resModel,
                viewId: detail.searchViewId,
                viewType: detail.viewType,
            });
        }
    },
};
