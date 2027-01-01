import { Component, onWillDestroy, proxy, t, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { makeContext } from "@web/core/context";
import { CopyButton } from "@web/core/copy_button/copy_button";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { ago, wrong } from "./words";

// How it goes: one sentence, what waits for somebody, what travelled, and the few things that can be set.
export class Running extends Component {
    static template = "crm_highlevel.Running";
    static components = { CopyButton };
    props = useProps({ page: t.object(), call: t.function(), show: t.function() });

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        const { minutes, site } = this.props.page;
        this.state = proxy({ minutes, site, saved: false, busy: false, error: "", now: 0 });
        this.ago = ago;
        const timer = setInterval(() => this.state.now++, 20000); // "2 minutes ago" gets older by itself
        onWillDestroy(() => clearInterval(timer));
    }

    // ---- the sentence at the top ----
    get mark() {
        const page = this.props.page;
        return page.question ? "ask" : page.state === "paused" ? "paused" : page.trouble ? "trouble" : page.looking || page.progress || !page.last ? "busy" : "well";
    }

    get icon() {
        return { ask: "question_mark", paused: "pause", trouble: "warning", busy: "autorenew", well: "check" }[this.mark];
    }

    get title() {
        const { progress } = this.props.page;
        return {
            ask: _t("Waiting for your answer"), paused: _t("Paused"), trouble: _t("Not in step"), well: _t("In step"),
            busy: progress ? _t("Bringing leads: %s of %s", ...progress) : _t("Looking …"),
        }[this.mark];
    }

    get sentence() {
        const { last, leads, teams } = this.props.page;
        const where = teams.map((team) => team.name).join(", ");
        if (!last) {
            return _t("The first look brings everything in %s. That can take a moment.", where);
        }
        const what = leads === 1 ? _t("1 lead in %s.", where) : _t("%s leads in %s.", leads, where);
        return `${what} ${_t("Last look: %s.", ago(last))}`;
    }

    get perDay() {
        const { calls, minutes } = this.props.page;
        return calls ? _t("The last look took %s calls. At this pace that is about %s a day. GoHighLevel allows 200,000, for all programs together.", calls,
            Math.round((calls * 1440) / minutes).toLocaleString()) : "";
    }

    get question() {
        const { what, count, names } = this.props.page.question;
        const more = count > names.length ? _t(" and %s more", count - names.length) : "";
        return {
            names: names.join(", ") + more,
            ...{
                going: {
                    title: _t("%s leads changed in Odoo at once", count), yes: _t("Yes, send them"), no: _t("No, take it back"),
                    words: _t("They have not gone to GoHighLevel yet, because each of them could set off a message to a customer there. If it was a mistake, Odoo gives these leads back what they have in GoHighLevel."),
                },
                coming: {
                    title: _t("%s leads changed in GoHighLevel at once", count), yes: _t("Yes, take it over"), no: _t("Look again first"),
                    words: _t("Odoo has not taken it over yet. If it was a mistake, put it right in GoHighLevel, and then look again."),
                },
                missing: {
                    title: _t("%s leads are not in GoHighLevel any more", count), yes: _t("Yes, archive them"), no: _t("Look again first"),
                    words: _t("If somebody deleted them there on purpose, Odoo archives them. If not, bring them back in GoHighLevel, and then look again."),
                },
            }[what],
        };
    }

    // ---- buttons ----
    async do(method, ...args) {
        if (this.state.busy) {
            return false;
        }
        Object.assign(this.state, { busy: true, error: "", saved: false });
        try {
            await this.props.call(method, ...args);
            return true;
        } catch (error) {
            this.state.error = wrong(error);
            return false;
        } finally {
            this.state.busy = false;
        }
    }

    async save() {
        this.state.saved = await this.do("save_settings", Number(this.state.minutes) || 0, this.state.site);
        if (this.state.saved) {
            Object.assign(this.state, { minutes: this.props.page.minutes, site: this.props.page.site });
        }
    }

    sure(title, body, confirmLabel, method) {
        this.dialog.add(ConfirmationDialog, { title, body, confirmLabel, confirm: () => this.do(method), cancel: () => {} });
    }

    disconnect() {
        this.sure(_t("Disconnect?"), _t("Odoo forgets the key. The leads stay in Odoo and in GoHighLevel, but nothing travels any more. With a key for the same account it goes on where it stopped."),
            _t("Disconnect"), "disconnect");
    }

    newAddress() {
        this.sure(_t("Make a new address?"), _t("The old one stops working at once. Put the new one into the workflow in GoHighLevel."), _t("Make a new one"), "new_address");
    }

    openLead(id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: "crm.lead", res_id: id, views: [[false, "form"]] });
    }

    // The pipeline with this team chosen at the top, as if somebody had chosen it there. This is where Odoo remembers it.
    async openTeam(id) {
        // Odoo keeps its list of teams in the browser, and doesn't know a new one until it has asked again.
        await new Promise((ready, no) => {
            const teams = this.orm.cache({ type: "disk", update: "always", callback: ready }).call("crm.team", "get_team_switcher_data");
            teams.catch(no);
        });
        browser.localStorage.setItem("crm.switcher_team_id", JSON.stringify(id));
        const action = await this.action.loadAction("crm.crm_lead_action_pipeline");
        const everybody = { search_default_assigned_to_me: 0 };
        return this.action.doAction({ ...action, context: makeContext([action.context, everybody]) });
    }

    openDiary() {
        return this.action.doAction("crm_highlevel.action_trips");
    }

    time(when) {
        return deserializeDateTime(when).toLocaleString({ hour: "numeric", minute: "2-digit" });
    }
}
