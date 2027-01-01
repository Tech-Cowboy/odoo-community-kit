import { Component, onPatched, proxy, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { wrong } from "./words";

// The key. The list of what it has to be allowed is also the list of what is still missing.
export class Connect extends Component {
    static template = "crm_highlevel.Connect";
    props = useProps({ page: t.object(), call: t.function(), show: t.function() });

    setup() {
        this.state = proxy({ key: "", busy: false, error: "", other: null });
        this.mark = "off";
        this.icon = "link";
        // What is missing is said above the key, and on a phone that is out of sight.
        onPatched(() => {
            if (this.asked && !this.state.busy) {
                this.asked = false;
                document.querySelector(".o_highlevel_page .o_highlevel_ask")?.scrollIntoView({ block: "nearest" });
            }
        });
    }

    get missing() {
        return this.props.page.missing;
    }

    get missingWords() {
        const count = this.missing.length;
        return count === 1 ? _t("The key works. One permission is still missing.") : _t("The key works. %s permissions are still missing.", count);
    }

    // Without a key, the one that Odoo has is tried again: permissions can be added to it in GoHighLevel.
    async connect(other = false) {
        const { key } = this.state;
        if (this.state.busy || (!key.trim() && !this.missing.length)) {
            this.state.error = this.state.busy ? "" : _t("Paste the key first.");
            return;
        }
        Object.assign(this.state, { busy: true, error: "" });
        try {
            const answer = await this.props.call("connect", key, other);
            this.state.other = answer.other || null;
            if (!answer.other) {
                this.state.key = "";
                if (!answer.missing.length) {
                    this.props.show("");
                }
            }
        } catch (error) {
            this.state.error = wrong(error);
        }
        this.state.busy = false;
        this.asked = true;
    }

    onKey(ev) {
        this.state.key = ev.target.value;
        this.state.error = "";
    }
}
