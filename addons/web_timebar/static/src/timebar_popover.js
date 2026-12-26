import { Component, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { createElement } from "@web/core/utils/xml";
import { CARD_ATTRIBUTE } from "@web/views/card/card_arch_parser";
import { CardPopover } from "@web/views/card/card_popover/card_popover";
import { timeRange } from "./timebar_utils";

// The small card a press on a bar opens.
export class TimebarPopover extends Component {
    static template = "web_timebar.TimebarPopover";
    static components = { CardPopover };
    props = useProps({ record: t.object(), controller: t.object(), close: t.function() });

    get archInfo() {
        return this.props.controller.props.archInfo;
    }
    get cardProps() {
        const { controller, close, record } = this.props;
        return {
            close,
            fields: controller.props.fields,
            resModel: controller.props.resModel,
            resId: record.id,
            popoverNode: controller.props.arch,
            readonly: !controller.canEdit,
            rootClass: `o_timebar_card o_timebar_color_${record.color}`,
            context: controller.props.context,
            reloadOnClose: () => controller.model.show({}),
            getDefaultPopoverBody: () => this.body,
        };
    }
    get when() {
        const { record } = this.props;
        const { fields } = this.props.controller.props;
        const { start, stop } = record;
        const last = stop.minus({ milliseconds: 1 });
        const day = (date) => date.toFormat(date.year === luxon.DateTime.now().year ? "cccc, LLL d" : "ccc, LLL d, yyyy");
        if (!record.values[this.archInfo.start]) {
            return `${_t("Until")} ${day(last)}`;
        }
        if (fields[this.archInfo.stop].type === "date" || !this.archInfo.clock) {
            return start.hasSame(last, "day") ? day(last) : `${day(start)} – ${day(last)}`;
        }
        if (record.open) {
            return `${day(start)}, since ${start.toFormat("h:mm a")}`;
        }
        return start.hasSame(last, "day") ? `${day(start)}, ${timeRange(start, stop)}` : `${day(start)}, ${start.toFormat("h:mm a")} – ${day(stop)}, ${stop.toFormat("h:mm a")}`;
    }
    // Without a template of its own: when it is, and the fields of the view with their names.
    get body() {
        const { fields } = this.props.controller.props;
        const { values } = this.props.record;
        const row = (name, inside) => createElement("div", { class: "o_timebar_card_row" }, [createElement("span", { class: "text-muted" }, [name]), inside]);
        const rows = this.archInfo.cardFields
            .filter((node) => !["", false, null, undefined].includes(values[node.getAttribute("name")]) && values[node.getAttribute("name")]?.length !== 0)
            .map((node) => row(node.getAttribute("string") || fields[node.getAttribute("name")].string, node.cloneNode(true)));
        return createElement("t", { "t-name": CARD_ATTRIBUTE }, [createElement("div", { class: "o_timebar_card_when" }, [this.when]), ...rows]);
    }
}
