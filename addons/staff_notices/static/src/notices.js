// What this person still has to read. One place for all the pages: the strip at the top, its window, and the list "For you".
import { proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";

const AGAIN = 10 * 60 * 1000; // for a computer that is left on for days, and for a notice that ends in the meantime

export const noticesService = {
    dependencies: ["orm", "bus_service"],

    start(env, { orm, bus_service: bus }) {
        const state = proxy({ waiting: [] });

        async function look() {
            try {
                state.waiting = await orm.silent.call("staff.notice.reader", "waiting", []);
            } catch {
                // No connection at the moment. What is there stays there, and the next look is soon.
            }
        }

        /** Tells the server which wording was on the screen, so that nobody confirms words they haven't seen. */
        async function confirm(notice) {
            const said = await orm.call("staff.notice.reader", "confirm", [[notice.id], notice.number]);
            await look();
            return said;
        }

        bus.subscribe("staff_notices.waiting", look);
        document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && look());
        setInterval(look, AGAIN);
        look();
        return { state, look, confirm };
    },
};
registry.category("services").add("staff_notices", noticesService);
