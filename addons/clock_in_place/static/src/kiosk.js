// Odoo's own kiosk: the tablet says where it is as well. Whoever has the address of the kiosk could open it at home otherwise.
import kiosk from "@hr_attendance/public_kiosk/public_kiosk_app";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { whereAmI, whyNot } from "./where";

patch(kiosk.kioskAttendanceApp.prototype, {
    async makeRpcWithGeolocation(route, params) {
        this.ui.block();
        try {
            const { problem, ...spot } = await whereAmI();
            return await rpc(route, { ...params, ...spot });
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                error.data = { message: _t("There is no internet. Nothing was saved, please try again.") };
            }
            throw error;
        } finally {
            this.ui.unblock();
        }
    },

    async onManualSelection(employeeId, enteredPin) {
        try {
            await super.onManualSelection(employeeId, enteredPin);
        } catch (error) {
            if (!whyNot(error) && !(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.displayNotification(error.data.message);
            this.kioskReturn();
        }
    },
});
