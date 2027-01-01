// The strip at the top of every page, until the notice is confirmed. It takes one line, covers nothing, and the page below keeps working.
import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { WebClient } from "@web/webclient/webclient";

export class NoticeDialog extends Component {
    static template = "staff_notices.Dialog";
    static components = { Dialog };
    props = useProps({ notice: t.object(), close: t.function() });

    setup() {
        this.notices = useService("staff_notices");
        this.toast = useService("notification");
        this.state = proxy({ notice: this.props.notice, sending: false, again: false });
    }

    get notice() {
        return this.state.notice;
    }

    address(what) {
        return `/web/${what === "file" ? "content" : "image"}/staff.notice.reader/${this.notice.id}/${what}?unique=${this.notice.picture || this.notice.number}`;
    }

    async confirm() {
        this.state.sending = true; // a second press does nothing
        let said;
        try {
            said = await this.notices.confirm(this.notice);
        } finally {
            this.state.sending = false;
        }
        const newer = said === "changed" && this.notices.state.waiting.find((notice) => notice.id === this.notice.id);
        if (newer) {
            this.state.notice = newer; // the manager changed it while this window was open
            this.state.again = true;
            return;
        }
        this.toast.add(said === "over" ? _t("This notice is over.") : _t("Thank you. It is noted that you have read this."), { type: said === "over" ? "info" : "success" });
        this.props.close();
    }
}

export class NoticeBar extends Component {
    static template = "staff_notices.Bar";

    setup() {
        this.notices = useService("staff_notices");
        this.dialog = useService("dialog");
    }

    get waiting() {
        return this.notices.state.waiting;
    }

    get notice() {
        return this.waiting[0];
    }

    read() {
        this.dialog.add(NoticeDialog, { notice: this.notice });
    }
}

WebClient.components = { ...WebClient.components, NoticeBar };
