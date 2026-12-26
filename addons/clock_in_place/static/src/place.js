// On the page of a workplace: take the point from where somebody stands, and try whether clocking in works from there.
import { Component, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { steps, whereAmI } from "./where";

const EXACT = 60; // meters. A middle that is further off than this would be wrong for everybody
const DEGREE = 111195; // meters in one degree to the north

export class ClockHere extends Component {
    static template = "clock_in_place.ClockHere";
    props = useProps(standardWidgetProps);

    setup() {
        this.orm = useService("orm");
        this.found = proxy({ busy: false, spot: null, text: "", good: false, steps: [] });
    }

    get form() {
        const { point, reach, unit } = this.props.record.data;
        return { point, reach, unit };
    }
    /** The server reads the coordinates, so the picture and the map show what counts. Zero and zero means that it can't. */
    get middle() {
        const { latitude, longitude } = this.props.record.data;
        return latitude || longitude ? { latitude, longitude } : null;
    }
    get map() {
        const { latitude, longitude } = this.middle;
        return `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=17/${latitude}/${longitude}`;
    }
    /** Where somebody stands, in the little picture: the circle is 50 wide. Whoever is further away is at the edge of the picture. */
    get dot() {
        const { spot } = this.found;
        if (!spot || !this.middle) {
            return null;
        }
        const reach = this.form.reach * (this.form.unit === "feet" ? 0.3048 : 1) || 1;
        const up = ((spot.latitude - this.middle.latitude) * DEGREE) / reach;
        const right = ((spot.longitude - this.middle.longitude) * DEGREE * Math.cos((spot.latitude * Math.PI) / 180)) / reach;
        const fit = Math.min(1, 1.3 / (Math.hypot(up, right) || 1));
        return { x: 85 + 50 * right * fit, y: 85 - 50 * up * fit };
    }

    say(good, text, list = []) {
        Object.assign(this.found, { good, text, steps: list });
    }
    async look() {
        Object.assign(this.found, { busy: true, text: "", steps: [], spot: null });
        const { problem, ...spot } = await whereAmI();
        this.found.busy = false;
        if (problem === "insecure") {
            this.say(false, _t("Browsers only say where they are to pages with https. Paste the coordinates instead."));
        } else if (problem) {
            this.say(false, _t("This device doesn't say where it is."), steps("denied"));
        } else {
            this.found.spot = spot;
        }
        return this.found.spot;
    }
    async takeHere() {
        const spot = await this.look();
        if (spot && spot.accuracy > EXACT) {
            this.say(false, _t("This device only knows roughly where it is. Do this on a phone, standing in the middle of your workplace."), steps("rough"));
        } else if (spot) {
            // The clock on the wall comes along: a new Odoo thinks it is on UTC.
            await this.props.record.update({ point: `${spot.latitude.toFixed(5)}, ${spot.longitude.toFixed(5)}`, tz: luxon.DateTime.now().zoneName });
            this.say(true, _t("The middle is where you stand now."));
        }
    }
    async tryHere() {
        const spot = await this.look();
        if (spot) {
            const { answer, far, sure } = await this.orm.call("clock.place", "try_here", [this.form, spot.latitude, spot.longitude, spot.accuracy]);
            this.say(answer === "here", {
                here: _t("Yes. You're about %s from the middle.", far),
                away: _t("No. You're about %s from the middle.", far),
                rough: _t("This device only knows roughly where it is, give or take %s.", sure),
            }[answer], answer === "rough" ? steps("rough") : []);
        }
    }
}

registry.category("view_widgets").add("clock_here", { component: ClockHere });
