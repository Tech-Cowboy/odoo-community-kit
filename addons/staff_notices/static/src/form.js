// Two pieces of the manager's page: how many have read it, live, and the notice as people see it on a phone, while it is being written.
import { Component, onWillDestroy, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useRecordObserver } from "@web/model/relational_model/utils";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class NoticeScore extends Component {
    static template = "staff_notices.Score";
    props = useProps({ ...standardWidgetProps });

    setup() {
        const bus = useService("bus_service");
        const news = ({ notice }) => {
            const { record } = this.props;
            if (notice === record.resId && !record.dirty) {
                record.load();
            }
        };
        bus.subscribe("staff_notices.read", news);
        onWillDestroy(() => bus.unsubscribe("staff_notices.read", news));
    }

    get data() {
        return this.props.record.data;
    }

    get share() {
        return this.data.asked ? Math.round((100 * this.data.done) / this.data.asked) : 0;
    }
}
registry.category("view_widgets").add("notice_score", { component: NoticeScore });

export class NoticePhone extends Component {
    static template = "staff_notices.Phone";
    props = useProps({ ...standardWidgetProps });

    setup() {
        this.typed = proxy({ name: "", body: "" });
        useRecordObserver(({ data }) => Object.assign(this.typed, { name: data.name || "", body: data.body || "" }));
        // A field only tells the form what is in it when it is left. The phone shouldn't wait for that.
        const listen = ({ target }) => {
            const field = target.closest?.(".o_notice_form .o_field_widget[name=name], .o_notice_form .o_field_widget[name=body]");
            if (field) {
                this.typed[field.getAttribute("name")] = target.value;
            }
        };
        document.addEventListener("input", listen);
        onWillDestroy(() => document.removeEventListener("input", listen));
    }

    get data() {
        return this.props.record.data;
    }

    get writing() {
        return this.data.state === "draft" || this.data.changing;
    }

    /** The picture as it is in the form, saved or not. */
    get picture() {
        const { picture } = this.data;
        if (!picture) {
            return "";
        }
        const { resId } = this.props.record;
        return picture.content ? `data:${picture.mimetype || "image/jpeg"};base64,${picture.content}` : `/web/image/staff.notice/${resId}/picture?unique=${picture.checksum || picture.size}`;
    }
}
registry.category("view_widgets").add("notice_phone", { component: NoticePhone });
