// The bar at the bottom of a phone: four places, and "All apps" for everything else.
import { Component, signal } from "@odoo/owl";
import { useBus, useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";
import { WebClient } from "@web/webclient/webclient";

const HOLD = 500; // milliseconds after which a finger doesn't open a place any more but changes it

export class PhoneBar extends Component {
    static template = "web_phone_bar.PhoneBar";

    setup() {
        const { bus, services } = this.env;
        this.bar = useService("phone_bar");
        this.menus = useService("menu");
        // Both only where they are installed: Discuss for the unread messages, and the home screen of web_tiles.
        this.discuss = "mail.store" in services ? useService("mail.store") : null;
        this.tiles = "tiles" in services ? useService("tiles") : null;
        this.page = signal(null); // what is open, by the ID or the address of its action. Of a whole path it is the first page.
        this.opening = signal(null); // the place whose page is on its way
        const action = useService("action");
        const look = () => this.page.set(action.currentController?.state.actionStack?.[0]?.action);
        useBus(bus, "ACTION_MANAGER:UI-UPDATED", look);
        look();
    }

    /** The place that is open: the one with exactly this page, or else the one of this app. */
    get here() {
        const places = this.bar.places();
        const isOpen = (menu) => this.page() && [menu.actionID, menu.actionPath].includes(this.page());
        return (places.find(isOpen) || places.find((menu) => menu.id === this.menus.getCurrentApp()?.id))?.id;
    }

    /** The one button in color. It answers the finger at once, also when the page takes a moment. */
    get marked() {
        return this.opening() || (this.isHome ? "apps" : this.here);
    }

    async open(place) {
        this.opening.set(place.id);
        try {
            await this.menus.selectMenu(place);
        } finally {
            this.opening.set(null);
        }
    }

    /** All apps: our home screen, or Odoo's own list at the side. */
    openApps() {
        this.isHome === undefined ? this.env.bus.trigger("PHONE-BAR:APPS") : this.tiles.toggle();
    }

    /** Whether the home screen is open. Undefined where there is none, or where this person has switched it off. */
    get isHome() {
        return this.tiles?.isOn() ? this.tiles.isOpen() : undefined;
    }

    // ---- unread messages -------------------------------------------------------------------------------------------------------------

    /** How many chats have something new, on the button of Discuss. If Discuss isn't on the bar, it is behind "All apps". */
    unread(button) {
        const isDiscuss = ({ xmlid }) => xmlid === "mail.menu_root_discuss";
        const where = this.bar.places().find(isDiscuss) || (this.menus.getApps().some(isDiscuss) && "apps");
        const { messagingMenu, showPushPermissionRequest } = (button === where && this.discuss) || {};
        const count = Math.max((messagingMenu?.globalCounter || 0) - (showPushPermissionRequest ? 1 : 0), 0); // Odoo's wish to send notifications is no chat
        return count > 99 ? "99+" : count;
    }

    // ---- holding a place -------------------------------------------------------------------------------------------------------------

    onPointerDown({ clientX, clientY }, place) {
        const isFar = (ev) => Math.hypot(ev.clientX - clientX, ev.clientY - clientY) > 10;
        const timer = setTimeout(() => {
            this.bar.choose(place);
            // Letting go counts as a click, on the bar or on what has opened above it. It isn't meant as one.
            window.addEventListener("click", stopClick, { capture: true });
        }, HOLD);
        const stopClick = (ev) => {
            ev.preventDefault();
            ev.stopImmediatePropagation();
        };
        const end = (ev) => {
            if (ev.type === "pointermove" && !isFar(ev)) {
                return;
            }
            clearTimeout(timer);
            setTimeout(() => window.removeEventListener("click", stopClick, { capture: true }), 50); // the click comes right after it
            for (const type of ["pointermove", "pointerup", "pointercancel"]) {
                window.removeEventListener(type, end);
            }
        };
        for (const type of ["pointermove", "pointerup", "pointercancel"]) {
            window.addEventListener(type, end);
        }
    }
}

patch(WebClient.prototype, {
    setup() {
        super.setup();
        this.phoneBar = useService("phone_bar");
    },
});
WebClient.components = { ...WebClient.components, PhoneBar };

patch(NavBar.prototype, {
    setup() {
        super.setup();
        useBus(this.env.bus, "PHONE-BAR:APPS", () => Object.assign(this.state, { isAppMenuSidebarOpened: true, isAllAppsMenuOpened: true }));
    },
});
