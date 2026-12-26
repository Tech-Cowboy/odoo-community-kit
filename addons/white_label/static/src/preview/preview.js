import { Component, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { KeepLast } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useRecordObserver } from "@web/model/relational_model/utils";
import { fileTypeMagicWordMap } from "@web/views/fields/image/image_field";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** Settings > Your brand: the login page, a screen, a phone and an email, drawn with what is in the form right now, saved or not. */
export class WhiteLabelPreview extends Component {
    static template = "white_label.Preview";
    props = useProps({ ...standardWidgetProps });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ colors: {}, notes: [] });
        this.last = new KeepLast();
        // The server decides about readable colors, with the same rule as when saving.
        useRecordObserver(async ({ data }) => {
            const picked = [data.brand_main_color, data.brand_accent_color, data.brand_panel_color].map((color) => color || "");
            Object.assign(this.state, await this.last.add(this.orm.call("white.label", "preview", picked)));
        });
    }

    get data() {
        return this.props.record.data;
    }

    get name() {
        return this.data.brand_name || "";
    }

    get help() {
        return this.data.brand_support || "";
    }

    /** What fits under an icon on a phone, like short() in controllers/main.py. */
    get shortName() {
        let line = "";
        for (const word of this.name.split(/\s+/)) {
            if (`${line} ${word}`.trim().length > 12) {
                break;
            }
            line = `${line} ${word}`.trim();
        }
        return line || this.name.slice(0, 12);
    }

    get variables() {
        return Object.entries(this.state.colors)
            .map(([name, color]) => `--wl-${name.replaceAll("_", "-")}: ${color}`)
            .join("; ");
    }

    picture(name) {
        const content = this.data[name]?.content;
        return content && `data:image/${fileTypeMagicWordMap[content[0]] || "png"};base64,${content}`;
    }

    get panelStyle() {
        const picture = this.picture("brand_panel_image");
        return picture ? `background-image: url("${picture}")` : "";
    }
}

registry.category("view_widgets").add("white_label_preview", { component: WhiteLabelPreview });
