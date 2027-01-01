import { Component, onMounted, proxy, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { wrong } from "./words";

// Which pipelines, and what would happen. Nothing is written before somebody presses Start.
export class Choose extends Component {
    static template = "crm_highlevel.Choose";
    props = useProps({ page: t.object(), call: t.function(), show: t.function() });

    setup() {
        this.state = proxy({ pipelines: null, closed: true, preview: null, busy: false, error: "" });
        this.mark = "ready";
        this.icon = "check";
        this.kinds = { open: _t("Open"), won: _t("Won"), lost: _t("Lost"), abandoned: _t("Given up") };
        onMounted(() => this.ask(async () => (this.state.pipelines = await this.props.call("pipelines"))));
    }

    async ask(what) {
        if (this.state.busy) {
            return;
        }
        Object.assign(this.state, { busy: true, error: "" });
        try {
            await what();
        } catch (error) {
            this.state.error = wrong(error);
        }
        this.state.busy = false;
    }

    get chosen() {
        return (this.state.pipelines || []).filter((line) => line.chosen).map((line) => line.id);
    }

    change(what) {
        what();
        this.state.preview = null; // it was about something else
    }

    look() {
        return this.ask(async () => (this.state.preview = await this.props.call("preview", this.chosen, this.state.closed)));
    }

    start() {
        return this.ask(async () => {
            await this.props.call("start", this.chosen, this.state.closed);
            this.props.show("");
        });
    }

    /** Odoo's automation rules for leads: those that rest while old leads come, and those that can't. */
    get rules() {
        return this.state.preview.rules;
    }

    get newWords() {
        const { new: count, known } = this.state.preview;
        if (!count) {
            return known ? _t("No new leads. %s are here already.", known) : _t("There are no leads yet.");
        }
        return count === 1 ? _t("1 lead comes to Odoo") : _t("%s leads come to Odoo", count);
    }

    /** What the table adds up to: the new ones, those that get linked, and those that are in step already. */
    get thereWords() {
        const { lines, known } = this.state.preview;
        const all = lines.reduce((sum, line) => sum + Object.keys(this.kinds).reduce((more, kind) => more + line[kind], 0), 0);
        return known ? _t("GoHighLevel has %(all)s in these pipelines, and %(known)s of them are in step already:", { all, known }) : _t("GoHighLevel has %s in these pipelines:", all);
    }
}
