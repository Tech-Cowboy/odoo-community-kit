import { useEnv } from "@odoo/owl";
import { ConnectionLostError } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";

// "9:00 – 11:30 AM"
export function timeRange(start, stop) {
    const sameHalf = start.toFormat("a") === stop.toFormat("a");
    return `${start.toFormat(sameHalf ? "h:mm" : "h:mm a")} – ${stop.toFormat("h:mm a")}`;
}

// Sends a change, says so when there is no connection, and reads the page again whatever happens. Returns the answer, or nothing.
export function useSend(state, reload) {
    const { notification } = useEnv().services;
    const unlessLost = (error) => {
        if (!(error instanceof ConnectionLostError)) {
            throw error;
        }
    };
    return async (key, call) => {
        state.busy = key;
        try {
            return (await call()) ?? true;
        } catch (error) {
            unlessLost(error);
            notification.add(_t("There is no connection right now, so this was not saved. Please try again."), { type: "danger" });
        } finally {
            try {
                await reload().catch(unlessLost);
            } finally {
                state.busy = false;
            }
        }
    };
}
