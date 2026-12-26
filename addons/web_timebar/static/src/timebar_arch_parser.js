import { exprToBoolean } from "@web/core/utils/strings";
import { visitXML } from "@web/core/utils/xml";

const SCALES = ["day", "week", "month", "quarter", "year"];
const list = (text) => (text || "").split(",").map((part) => part.trim()).filter(Boolean);

export class TimebarArchParser {
    parse(arch, models, resModel) {
        const { fields } = models[resModel];
        const attribute = (name) => arch.getAttribute(name) || "";
        const flag = (name, otherwise) => exprToBoolean(attribute(name), otherwise);
        const known = list(attribute("scales")).filter((scale) => SCALES.includes(scale));
        const scales = known.length ? known : SCALES;
        const names = new Set(["display_name"]);
        for (const name of ["date_start", "date_stop", "color", "progress", "label"]) {
            attribute(name) && names.add(attribute(name));
        }
        const total = attribute("total");
        fields[total] && names.add(total);
        const cardFields = [];
        let templates = null;
        visitXML(arch, (node) => {
            if (node.tagName === "templates") {
                templates = node;
                return false;
            }
            if (node.tagName === "field") {
                names.add(node.getAttribute("name"));
                node.getAttribute("invisible") || cardFields.push(node);
            }
        });
        const decorations = [...arch.attributes]
            .filter(({ name }) => name.startsWith("decoration-"))
            .map(({ name, value }) => ({ look: name.slice("decoration-".length), when: value }));
        const [from, until] = (attribute("default_hours") || "9-17").split("-").map(Number);
        const resize = attribute("resize");
        return {
            canCreate: flag("create", true),
            canEdit: flag("edit", true),
            canDelete: flag("delete", true),
            cardFields,
            color: attribute("color"),
            decorations,
            defaultGroupBy: list(attribute("rows") || attribute("default_group_by")),
            defaultScale: scales.includes(attribute("default_scale")) ? attribute("default_scale") : scales.includes("week") ? "week" : scales[0],
            emptyRows: flag("empty_rows", false),
            fixedRows: flag("fixed_rows", false),
            fieldNames: [...names].filter((name) => fields[name]),
            formViewId: parseInt(attribute("form_view_id"), 10) || false,
            hours: { from, until },
            label: attribute("label") || "display_name",
            progress: attribute("progress"),
            resizeScales: resize ? list(resize) : SCALES,
            scales,
            start: attribute("date_start"),
            stop: attribute("date_stop"),
            templates,
            times: flag("times", false),
            clock: attribute("times") !== "0",
            title: attribute("string"),
            total,
            unavailable: flag("display_unavailability", false),
        };
    }
}
