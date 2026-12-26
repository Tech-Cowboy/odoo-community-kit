import { Component, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { debounce } from "@web/core/utils/timing";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/** A color to pick or to type. The form follows while the mouse is still moving, so the preview does too. */
export class BrandColor extends Component {
    static template = "white_label.BrandColor";
    props = useProps({ ...standardFieldProps });

    setup() {
        this.pick = debounce((ev) => this.save(ev.target), 80);
    }

    get color() {
        return this.props.record.data[this.props.name] || "";
    }

    save(input) {
        let digits = input.value.trim().replace(/^#/, "").toLowerCase();
        if (/^[0-9a-f]{3}$/.test(digits)) {
            digits = [...digits].map((digit) => digit + digit).join("");
        }
        if (/^[0-9a-f]{6}$/.test(digits)) {
            this.props.record.update({ [this.props.name]: `#${digits}` });
        } else {
            input.value = this.color; // not a color: back to the last one
        }
    }
}

registry.category("fields").add("brand_color", {
    component: BrandColor,
    supportedTypes: ["char"],
    extractProps: (_, { readonly }) => ({ readonly }),
});
