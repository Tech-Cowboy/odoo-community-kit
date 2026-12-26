// What is on the bar at the bottom of a phone, and whether there is one.
import { signal } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { PhoneBarDialog } from "./phone_bar_dialog";

export const phoneBarService = {
    dependencies: ["dialog", "menu", "pwa", "ui"],

    start(env, { dialog, menu, pwa, ui }) {
        const isOn = signal(Boolean(user.settings.phone_bar) && !pwa.isScopedApp);
        const own = signal((user.settings.phone_bar_places || "").split(",").filter(Boolean).map(Number));
        const company = session.phone_bar?.[user.activeCompany?.id] || []; // models/res_company.py: its four, and a few more
        const isTyping = signal(false);

        // The keyboard takes half of a phone. While it is open, the rest is for the page.
        const tallest = {}; // for each width, because a phone can also lie on its side
        function lookForKeyboard() {
            const { height, scale, width } = window.visualViewport;
            const [across, up] = [Math.round(width * scale), height * scale]; // not smaller only because somebody zooms in
            tallest[across] = Math.max(tallest[across] || 0, up);
            isTyping.set(up < tallest[across] * 0.75 && Boolean(document.activeElement?.closest("input, textarea, [contenteditable='true']")));
        }
        window.visualViewport.addEventListener("resize", lookForKeyboard);
        lookForKeyboard();

        // The switch in the preferences works at once.
        rpcBus.addEventListener("RPC:RESPONSE", ({ detail: { data, error } }) => {
            const { args, method, model } = data.params;
            if (!error && model === "res.users" && ["web_save", "write"].includes(method) && args[0].includes(user.userId) && "phone_bar" in args[1]) {
                isOn.set(args[1].phone_bar);
                user.updateUserSettings("phone_bar", isOn());
            }
        });

        function setPlaces(ids) {
            own.set(ids);
            return user.setUserSettings("phone_bar_places", ids.join(","));
        }

        return {
            isThere: () => isOn() && ui.isSmall,
            isTyping,
            isOwn: () => own().length > 0,

            /** The four places. A person's own come first. One that is gone, because its app was taken off, makes room for the next. */
            places: () => [...new Set([...own(), ...company])].map((id) => menu.getMenu(id)).filter(Boolean).slice(0, 4),
            setPlaces,
            /** Back to the four of the company. */
            reset: () => setPlaces([]),

            /** Lets this person choose what stands in one of the places, the first being 0. */
            choose: (place = 0) => dialog.add(PhoneBarDialog, { place }),
        };
    },
};
registry.category("services").add("phone_bar", phoneBarService);

// The other way to it, for whoever doesn't know that a place can be held: in the menu behind one's own picture.
registry.category("user_menuitems").add("phone_bar", () => {
    const bar = useService("phone_bar");
    return { type: "item", id: "phone_bar", description: _t("My Phone Bar"), hide: !bar.isThere(), callback: () => bar.choose(), sequence: 55 };
});
