// "Tell the team": who gets a message and about what, before anything goes out.
import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export class TellDialog extends Component {
    static template = "week_schedule.TellDialog";
    static components = { Dialog };
    props = useProps({ first: t.string(), told: t.function(), print: t.function(), close: t.function() });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ people: [], words: "", busy: false });
        onWillStart(async () => {
            this.state.people = await this.orm.call("week.schedule", "news", [this.props.first]);
        });
    }

    get getting() {
        return this.state.people.filter(({ way, me }) => way && !me);
    }
    /** Nobody can send them anything. */
    get without() {
        return this.state.people.filter(({ way }) => !way).map(({ name }) => name).join(", ");
    }
    get does() {
        const { length } = this.getting;
        return length === 1 ? _t("Tell %s", this.getting[0].name.split(" ")[0]) : _t("Tell %s people", length);
    }
    get nothing() {
        return this.without ? _t("Nobody would get a message.") : _t("There is nothing new to tell about this week.");
    }
    way({ way }) {
        return way === "odoo" ? _t("Message in Odoo") : _t("Email");
    }
    label({ what, was }) {
        return { new: _t("New"), changed: _t("Changed"), gone: _t("Taken off"), moved: _t("Moved, was %s", was) }[what];
    }
    async tell() {
        this.state.busy = true;
        try {
            const answer = await this.orm.call("week.schedule", "tell", [this.props.first, this.state.words]);
            this.props.close();
            await this.props.told(answer);
        } finally {
            this.state.busy = false;
        }
    }
}
