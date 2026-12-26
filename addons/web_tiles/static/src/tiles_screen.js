// The home screen itself: a greeting, one field that finds everything, and every app as a tile with what waits there.
import { Component, onMounted, onPatched, signal } from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { useSortable } from "@web/core/utils/sortable_owl";
import { useTilesSearch } from "./tiles_search";
import { nameOf } from "./tiles_service";

const { DateTime } = luxon;

export class TilesScreen extends Component {
    static template = "web_tiles.TilesScreen";
    root = signal.ref();
    field = signal.ref();
    grid = signal.ref();
    opening = signal(null); // the app whose page is on its way

    setup() {
        const { services } = this.env;
        this.tiles = useService("tiles");
        this.menus = useService("menu");
        this.discuss = "mail.store" in services ? useService("mail.store") : null; // only where Discuss is installed
        this.search = useTilesSearch();
        this.nameOf = nameOf;
        // With a mouse a tile moves at once, with a finger after a moment, because a finger also scrolls.
        useSortable({ ref: this.grid, elements: ".o_tile", cursor: "grabbing", touchDelay: 350, onDrop: ({ element, previous }) => this.moveAfter(element, previous) });
        // On a phone the keyboard would cover half of the tiles.
        onMounted(() => (hasTouch() ? this.root() : this.field()).focus());
        onPatched(() => this.root().querySelector(".o_tiles_result.o_chosen")?.scrollIntoView({ block: "nearest" }));
    }

    // ---- texts -----------------------------------------------------------------------------------------------------------------------

    get greeting() {
        const { hour } = DateTime.now();
        const name = (user.name || "").split(" ")[0];
        return hour < 12 ? _t("Good morning, %s", name) : hour < 18 ? _t("Good afternoon, %s", name) : _t("Good evening, %s", name);
    }

    get today() {
        return DateTime.now().toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }

    get summary() {
        const count = this.tiles.apps().flatMap((app) => this.waiting(app)).reduce((sum, [number]) => sum + number, 0);
        return count === 1 ? _t("1 thing is waiting for you") : count ? _t("%s things are waiting for you", count) : _t("Nothing is waiting for you");
    }

    /** What waits behind a tile, as [[how many, of what], …]. Unread chats come live from Discuss, the rest from models/tiles.py. */
    waiting(app) {
        const { messagingMenu, showPushPermissionRequest } = (app.xmlid === "mail.menu_root_discuss" && this.discuss) || {};
        const unread = Math.max((messagingMenu?.globalCounter || 0) - (showPushPermissionRequest ? 1 : 0), 0); // Odoo's wish to send notifications is no chat
        return [...(unread ? [[unread, _t("new")]] : []), ...(this.tiles.numbers()[nameOf(app)] || [])];
    }

    // ---- tiles -----------------------------------------------------------------------------------------------------------------------

    /** As many tiles in a row as fill the last row best. Few apps get few and wide tiles. */
    get columns() {
        const count = this.tiles.apps().length;
        const gaps = (columns) => (columns - (count % columns)) % columns;
        return count < 6 ? Math.max(count, 2) : (count > 24 ? [8, 7, 6] : count > 12 ? [6, 7, 5] : [6, 5, 4]).reduce((best, one) => (gaps(one) < gaps(best) ? one : best));
    }

    /** The two kinds of icons that Odoo knows: a picture, or a sign of the icon font with its two colors. */
    sign(app) {
        const [icon, color, ground] = app.webIconData ? [] : (app.webIcon || "").split(",");
        return icon && { icon, style: `color: ${color}; background: ${ground}` };
    }

    href(app) {
        return `/odoo/${app.actionPath || `action-${app.actionID}`}`;
    }

    async open(menu) {
        this.opening.set(menu.id);
        try {
            await this.menus.selectMenu(menu);
        } finally {
            this.opening.set(null);
        }
    }

    moveAfter(element, previous) {
        const names = this.tiles.apps().map(nameOf).filter((name) => name !== element.dataset.app);
        names.splice(previous ? names.indexOf(previous.dataset.app) + 1 : 0, 0, element.dataset.app);
        return this.tiles.setOrder(names);
    }

    /** Empty again, and ready for the next word. */
    clear() {
        this.search.type("");
        this.field().value = ""; // at once: the next letter may be typed before the screen is drawn again
        this.field().focus();
    }

    // ---- keys ------------------------------------------------------------------------------------------------------------------------

    onKeydown(ev) {
        const { key, target } = ev;
        const inField = target === this.field();
        const isSearching = Boolean(this.search.text());
        if (ev.ctrlKey || ev.metaKey || ev.altKey) {
            return;
        }
        if (key === "Escape") {
            isSearching ? this.clear() : this.tiles.close();
        } else if (isSearching && ["ArrowDown", "ArrowUp"].includes(key)) {
            this.search.move(key === "ArrowDown" ? 1 : -1);
        } else if (isSearching && inField && key === "Enter") {
            this.search.open();
        } else if (!isSearching && key.startsWith("Arrow") && (!inField || key === "ArrowDown")) {
            this.step(key, target.closest(".o_tile"), ev.shiftKey);
        } else if (!inField && key.length === 1 && key !== " ") {
            this.field().focus(); // whoever starts typing is looking for something: the letter lands in the field
            return;
        } else {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation(); // the page underneath doesn't get it
    }

    /** From tile to tile with the arrow keys. With Shift the tile comes along. */
    async step(key, from, isMoving) {
        const tiles = [...this.grid().querySelectorAll(".o_tile")];
        const inRow = tiles.filter((tile) => tile.offsetTop === tiles[0].offsetTop).length;
        const here = tiles.indexOf(from);
        const there = here < 0 ? 0 : here + { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -inRow, ArrowDown: inRow }[key];
        if (there < 0) {
            return this.field().focus();
        }
        const to = tiles[Math.min(there, tiles.length - 1)];
        if (isMoving && from) {
            await this.moveAfter(from, there > here ? to : tiles[there - 1]);
            from.focus();
        } else {
            to.focus();
        }
    }
}
