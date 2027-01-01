import { Component, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/** No plan yet: choose a kind of event or an earlier event, see the whole list with its dates, and take it. */
export class PlanStart extends Component {
    static template = "event_plan.Start";
    props = useProps({ eventId: t.number(), event: t.object(), inArchive: t.boolean(), call: t.function() });

    preview = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.ui = useService("ui");
        this.state = proxy({ lists: [], earlier: [], chosen: null, preview: null });
        onWillStart(async () => {
            const { lists, earlier } = await this.orm.call("event.plan", "choices", [this.props.eventId]);
            Object.assign(this.state, { lists, earlier });
            const first = earlier.find(({ same }) => same) || lists[0];
            if (first) {
                await this.choose(first);
            }
        });
    }
    isChosen(choice) {
        return this.state.chosen?.source === choice.source && this.state.chosen.id === choice.id;
    }
    /** On a phone the list stands below the choices: go there, or nobody sees that something happened. */
    async onChoose(choice) {
        await this.choose(choice);
        if (this.ui.isSmall) {
            this.preview()?.scrollIntoView({ behavior: "smooth", block: "start" });
        }
    }
    async choose(choice) {
        this.state.chosen = choice;
        const preview = await this.orm.call("event.plan", "preview", [this.props.eventId, choice.source, choice.id]);
        if (this.isChosen(choice)) {
            this.state.preview = preview;
        }
    }
    make(choice) {
        return this.props.call("make", choice ? [this.props.eventId, choice.source, choice.id] : [this.props.eventId]);
    }
    bringBack() {
        return this.props.call("bring_back", [this.props.eventId]);
    }
}
