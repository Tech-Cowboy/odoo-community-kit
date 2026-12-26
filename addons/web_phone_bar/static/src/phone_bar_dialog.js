// Where somebody puts their own four places on the bar. Every tap counts at once, there is nothing to save.
import { Component, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { normalize } from "@web/core/l10n/utils/normalize";
import { useService } from "@web/core/utils/hooks";

export class PhoneBarDialog extends Component {
    static template = "web_phone_bar.Dialog";
    static components = { Dialog };
    props = useProps({ place: t.number(), close: t.function() });

    setup() {
        this.bar = useService("phone_bar");
        this.menus = useService("menu");
        this.place = signal(this.props.place); // the place that changes, the first being 0
        this.text = signal("");
    }

    /** Four of them, also for somebody who has fewer apps than that. */
    get places() {
        return Object.assign(Array(4).fill(null), this.bar.places());
    }

    /** All apps. Whoever types gets their pages too, because one page is often what somebody needs on the way. */
    get choices() {
        const typed = normalize(this.text().trim());
        const menus = typed ? this.menus.getAll().filter((menu) => menu.actionID && normalize(menu.name).includes(typed)) : this.menus.getApps();
        return menus.map((menu) => ({ menu, app: this.menus.getMenu(menu.appID), isApp: menu.id === menu.appID })).sort((one, other) => other.isApp - one.isApp);
    }

    choose({ id }) {
        const ids = this.places.map((menu) => menu?.id);
        const other = ids.indexOf(id);
        if (other >= 0) {
            ids[other] = ids[this.place()]; // it is on the bar already, so the two change places
        }
        ids[this.place()] = id;
        return this.bar.setPlaces(ids.filter(Boolean));
    }
}
