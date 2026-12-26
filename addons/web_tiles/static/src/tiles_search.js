// The search on the home screen. Apps and their pages are there at once, records follow as soon as the server has found them.
import { signal } from "@odoo/owl";
import { normalize } from "@web/core/l10n/utils/normalize";
import { _t } from "@web/core/l10n/translation";
import { KeepLast } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { nameOf } from "./tiles_service";

const PAGES = 6; // so many pages at most

const wordsOf = (text) => normalize(text).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
const begins = (name, typed) => wordsOf(name).some((word) => word.startsWith(typed));

export function useTilesSearch() {
    const orm = useService("orm");
    const menus = useService("menu");
    const action = useService("action");
    const last = new KeepLast(); // an answer that comes late doesn't replace a newer one
    const text = signal("");
    const local = signal([]);
    const records = signal([]);
    const chosen = signal(0);
    const isWaiting = signal(false);

    /** Every page of an app, with the names of what it is in. */
    function pagesOf(app, menu = app, path = []) {
        const inside = menu.childrenTree.flatMap((child) => pagesOf(app, child, menu === app ? path : [...path, menu.name]));
        return menu !== app && menu.actionID ? [{ menu, app, name: menu.name, more: [app.name, ...path].join(" > ") }, ...inside] : inside;
    }

    function lookThroughMenus() {
        const typed = wordsOf(text());
        const apps = menus.getApps().map((app) => menus.getMenuAsTree(app.id));
        if (!typed.length) {
            return [];
        }
        const found = apps.filter((app) => typed.every((word) => begins(app.name, word)));
        const pages = apps.flatMap((app) => pagesOf(app)).filter(({ menu, name, app }) =>
            // "project stages" finds the stages of Project, but "project" alone doesn't bring all of its pages.
            typed.some((word) => begins(name, word)) && typed.every((word) => begins(name, word) || begins(app.name, word))
            && !(found.includes(app) && menu.actionID === app.actionID)); // the first page of an app is the same as the app
        return [
            { title: _t("Apps"), items: found.map((app) => ({ menu: app, app, name: app.name })) },
            { title: _t("Pages"), items: pages.slice(0, PAGES) },
        ].filter(({ items }) => items.length);
    }

    const askServer = useDebounced(async () => {
        try {
            const found = await last.add(orm.silent.call("web.tiles", "find", [text()]));
            const kinds = new Map();
            for (const { app, kind, ...record } of found) {
                kinds.has(kind) || kinds.set(kind, { title: kind, items: [] });
                kinds.get(kind).items.push({ ...record, app: menus.getApps().find((one) => nameOf(one) === app) });
            }
            records.set([...kinds.values()]);
        } finally {
            isWaiting.set(false);
        }
    }, 200);

    const search = {
        text, chosen, isWaiting,

        /** Everything found, in groups. Each item knows its place in the whole list, for the arrow keys. */
        get groups() {
            let place = 0;
            return [...local(), ...records()].map(({ title, items }) => ({ title, items: items.map((item) => ({ ...item, place: place++ })) }));
        },

        type(typed) {
            text.set(typed);
            local.set(lookThroughMenus());
            chosen.set(0);
            // Until the server has answered, only what still fits stays, so that Enter never opens something else.
            const fits = ({ name }) => wordsOf(typed).every((word) => begins(name, word));
            records.set(records().map(({ title, items }) => ({ title, items: items.filter(fits) })).filter(({ items }) => items.length));
            isWaiting.set(typed.trim().length > 1);
            if (isWaiting()) {
                askServer();
            } else {
                askServer.cancel();
                records.set([]);
            }
        },

        move(step) {
            const count = search.groups.reduce((sum, { items }) => sum + items.length, 0);
            count && chosen.set((chosen() + step + count) % count);
        },

        async open(item = search.groups.flatMap(({ items }) => items)[chosen()]) {
            if (item?.menu) {
                await menus.selectMenu(item.menu);
            } else if (item) {
                const page = await orm.call(item.model, "get_record_default_action", [[item.id]]);
                await action.doAction(page, { clearBreadcrumbs: true, onActionReady: () => menus.setCurrentMenu(item.app) });
            }
        },
    };
    return search;
}
