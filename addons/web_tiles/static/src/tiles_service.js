// The home screen lies over the page that is open, so going back to that page is at once and loses nothing. This service opens and
// closes it, and keeps the numbers on the tiles and the order in which this person wants them.
import { signal } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";

/** What an app is called in the saved order and in the numbers. One that somebody made by hand has no external ID. */
export const nameOf = (app) => app.xmlid || String(app.id);

export const tilesService = {
    dependencies: ["action", "menu", "orm", "pwa", "title"],

    start(env, { action, menu, orm, pwa, title }) {
        const isOn = signal(Boolean(user.settings.tiles_home) && !pwa.isScopedApp);
        const isOpen = signal(false);
        const numbers = signal({});
        const order = signal((user.settings.tiles_order || "").split(",").filter(Boolean));
        let before = {}; // of the page underneath: its title, and what had the cursor
        let ownStep = false; // opening it was a step in the history of the browser, so closing it is a step back

        function show(open) {
            isOpen.set(open);
            document.body.classList.toggle("o_tiles_open", open);
        }

        /** Home is a place of its own in the history of the browser. */
        function open() {
            if (isOpen()) {
                return;
            }
            before = { title: title.getParts().action, focus: document.activeElement };
            const address = browser.location.href;
            router.pushState({}, { replace: true, sync: true }); // no new step if the browser is there already, as after the login
            ownStep = browser.location.href !== address;
            show(true);
            title.setParts({ action: _t("Home") });
            load();
        }

        /** Back to the page underneath, as it was left. */
        function hide() {
            show(false);
            title.setParts({ action: before.title });
            before.focus?.focus?.();
        }

        function close() {
            const page = action.currentController;
            if (!page) {
                return; // Odoo has just started, there is nothing to go back to
            }
            if (ownStep && !router.current.actionStack) {
                browser.history.back(); // tiles_client.js does the rest, the same as for the browser's own button
            } else {
                router.pushState(page.state, { replace: true, sync: true });
                hide();
            }
        }

        async function load() {
            try {
                numbers.set(await orm.silent.call("web.tiles", "load", []));
            } catch (error) {
                if (!(error instanceof ConnectionLostError)) {
                    throw error;
                }
            }
        }

        // A page has been opened, from a tile or in any other way. It has its own title and its own address.
        env.bus.addEventListener("ACTION_MANAGER:UI-UPDATED", ({ detail: mode }) => mode !== "new" && show(false));
        // Somebody comes back to this tab, or takes the phone out of the pocket.
        document.addEventListener("visibilitychange", () => isOpen() && !document.hidden && load());
        // The switch in the preferences works at once.
        rpcBus.addEventListener("RPC:RESPONSE", ({ detail: { data, error } }) => {
            const { args, method, model } = data.params;
            if (!error && model === "res.users" && ["web_save", "write"].includes(method) && args[0].includes(user.userId) && "tiles_home" in args[1]) {
                isOn.set(args[1].tiles_home);
                user.updateUserSettings("tiles_home", isOn());
                isOpen() && !isOn() && action.currentController && close();
            }
        });

        return {
            isOn, isOpen, numbers, open, hide, close,
            toggle: () => (isOpen() ? close() : open()),

            /** The page that is open underneath, by the name of its app. */
            get underneath() {
                return isOpen() && action.currentController && (menu.getCurrentApp()?.name || before.title);
            },

            /** Every app of this person, in their own order. New ones come last. */
            apps() {
                const names = order();
                const place = (app) => names.indexOf(nameOf(app)) + 1 || names.length + 1;
                return [...menu.getApps()].sort((one, other) => place(one) - place(other));
            },

            setOrder(names) {
                order.set(names);
                return user.setUserSettings("tiles_order", names.join(","));
            },
        };
    },
};
registry.category("services").add("tiles", tilesService);
