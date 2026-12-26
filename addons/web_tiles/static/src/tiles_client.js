// Where the home screen meets Odoo: it is what opens after the login, it hears the Back button of the browser, and the button at the
// top left opens it. All of this only for people who have it switched on.
import { Portal } from "@odoo/owl";
import { router } from "@web/core/browser/router";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";
import { WebClient } from "@web/webclient/webclient";
import { TilesScreen } from "./tiles_screen";

patch(WebClient.prototype, {
    setup() {
        this.tiles = useService("tiles");
        super.setup();
    },

    /** The address changed, for example with the Back button. If it is that of the page underneath, that page is still there. */
    loadRouterState() {
        const page = this.actionService.currentController;
        if (this.tiles.isOpen() && page && router.stateToUrl(page.state) === router.stateToUrl(router.current)) {
            return this.tiles.hide();
        }
        return super.loadRouterState();
    },

    /** What Odoo shows when the address names no page: the first app, or our home screen. */
    _loadDefaultApp() {
        return this.tiles.isOn() ? this.tiles.open() : super._loadDefaultApp();
    },
});
WebClient.components = { ...WebClient.components, Portal, TilesScreen };

patch(NavBar.prototype, {
    setup() {
        super.setup();
        this.tiles = useService("tiles");
    },
});
