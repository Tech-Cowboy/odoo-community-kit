import { Component, proxy, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";

const STATES = [
    { key: "ask", name: _t("To ask"), steps: [["asked", _t("Asked")]] },
    { key: "asked", name: _t("Asked"), steps: [["agreed", _t("Agreed")], ["no", _t("Said no")]] },
    { key: "agreed", name: _t("Agreed"), steps: [] },
    { key: "no", name: _t("Said no"), steps: [] },
];

/** Who sponsors, delivers, plays or helps. From left to right: to ask, asked, agreed. */
export class PlanPartners extends Component {
    static template = "event_plan.Partners";
    static components = { Dropdown, DropdownItem };
    props = useProps({ eventId: t.number(), partners: t.array(), again: t.function() });

    setup() {
        this.orm = useService("orm");
        this.dialogs = useOwnedDialogs();
        this.state = proxy({ busy: false });
    }
    get columns() {
        return STATES.map((state) => ({ ...state, partners: this.props.partners.filter((partner) => partner.state === state.key) })).filter(
            ({ key, partners }) => key !== "no" || partners.length
        );
    }
    others(partner) {
        return STATES.filter(({ key }) => key !== partner.state);
    }
    async write(partner, values) {
        if (!this.state.busy) {
            this.state.busy = true;
            try {
                await this.orm.write("event.plan.partner", [partner.id], values);
                await this.props.again();
            } finally {
                this.state.busy = false;
            }
        }
    }
    open(partner) {
        this.dialogs(FormViewDialog, {
            resModel: "event.plan.partner", resId: partner?.id || false, title: partner ? partner.name : _t("Add a partner"), size: "lg", canExpand: false,
            context: { default_event_id: this.props.eventId }, onRecordSaved: () => this.props.again(),
        });
    }
    remove(partner) {
        this.dialogs(ConfirmationDialog, {
            title: _t("Delete %s?", partner.name), body: _t("The lines in the budget stay."), confirmLabel: _t("Delete"),
            confirm: async () => {
                await this.orm.unlink("event.plan.partner", [partner.id]);
                await this.props.again();
            },
            cancel: () => {},
        });
    }
}
