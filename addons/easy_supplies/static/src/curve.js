import { Component, t, useProps } from "@odoo/owl";
import { deserializeDate, deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { nice } from "./words";

const { DateTime } = luxon;
const WIDE = 420;
const HIGH = 150;
const EDGE = { left: 30, right: 12, top: 14, bottom: 24 };
const DAY = 24 * 60 * 60 * 1000;
const BACK = 100; // days shown at most

// How many there were, and when they will be gone. Between two counts nobody knows exactly, so the line goes straight from one to the other.
export class SupplyCurve extends Component {
    static template = "easy_supplies.Curve";
    props = useProps({ curve: t.array(), supply: t.object() });

    get drawing() {
        const now = DateTime.now().toMillis();
        const { supply } = this.props;
        const { per_day: pace, left } = supply;
        const events = this.props.curve.map((event) => ({ ...event, at: deserializeDateTime(event.when).toMillis() })).filter((event) => event.at > now - BACK * DAY);
        if (events.length < 2) {
            return null;
        }
        const points = [];
        let [level, at] = [0, events[0].at];
        for (const event of events) {
            if (event.kind === "came" && points.length) {
                level = Math.max(0, level - (pace * (event.at - at)) / DAY);
                points.push([event.at, level]); // what was probably left when it came
                level += event.change;
            } else {
                level = event.level;
            }
            points.push([event.at, level]);
            at = event.at;
        }
        points.push([now, left]);
        const gone = supply.until && supply.days ? Math.min(now + supply.days * DAY, now + (now - points[0][0]) * 0.8) : now;
        const reaches = supply.until && gone === now + supply.days * DAY;
        const most = Math.max(...points.map(([, y]) => y), 1);
        const x = (when) => EDGE.left + ((when - points[0][0]) / (gone - points[0][0])) * (WIDE - EDGE.left - EDGE.right);
        const y = (number) => HIGH - EDGE.bottom - (number / most) * (HIGH - EDGE.top - EDGE.bottom);
        const line = points.map(([when, number]) => `${x(when).toFixed(1)},${y(number).toFixed(1)}`).join(" ");
        const end = reaches ? 0 : Math.max(0, left - (pace * (gone - now)) / DAY);
        return {
            line, area: `${x(points[0][0])},${y(0)} ${line} ${x(now)},${y(0)}`, ahead: gone > now ? { x1: x(now), y1: y(left), x2: x(gone), y2: y(end) } : null,
            now: { x: x(now), y: y(left) }, ground: y(0), top: { y: y(most), text: nice(most < 10 ? Math.round(most * 2) / 2 : Math.round(most)) },
            first: DateTime.fromMillis(points[0][0]).toFormat("LLL d"), last: reaches ? _t("gone %s", deserializeDate(supply.until).toFormat("LLL d")) : "",
            close: x(gone) - x(now) < 90, // no room for both words below
        };
    }
}
