import { Component, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { CopyButton } from "@web/core/copy_button/copy_button";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const { DateTime } = luxon;
const SOON = 1500; // milliseconds until the page asks again while something is going on
const LATER = 30000;
const FIRST = 7; // lines of the list. The others are one click away.

const ICONS = { good: "check_circle", bad: "warning", busy: "autorenew", quiet: "info" };

function size(bytes) {
    const units = ["KB", "MB", "GB", "TB"];
    let number = bytes / 1000;
    while (number > 999.5 && units.length > 1) {
        number /= 1000;
        units.shift();
    }
    return `${number.toFixed(number < 99.5 && units[0] !== "KB" ? 1 : 0)} ${units[0]}`;
}

// How to bring one backup back: the two commands, ready to be copied.
class BringBack extends Component {
    static template = "nightly_backup.BringBack";
    static components = { CopyButton, Dialog };

    props = useProps();

    setup() {
        const { database, line, newest } = this.props;
        const which = newest ? "" : ` --backup ${line.name}`;
        this.copy = `docker compose exec backup odoo backup restore ${database}-copy -d ${database}${which}`;
        this.real = `docker compose exec -T backup odoo backup restore ${database} --real --sheet${which} < ${database}-emergency-sheet.txt`;
        this.words = { copy: _t("Copy"), copied: _t("Copied") };
    }
}

// The page of Nightly Backup. Everything on it comes from nightly.backup on the server, see models/backup.py.
export class NightlyBackup extends Component {
    static template = "nightly_backup.Page";
    static components = { Layout };

    props = useProps(standardActionServiceProps);

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.state = proxy({ data: null, all: false, busy: false });
        this.icons = ICONS;
        onWillStart(() => this.load());
        onWillDestroy(() => browser.clearTimeout(this.timer));
    }

    get data() {
        return this.state.data;
    }

    // ------------------------------------------------------------ keeping up to date
    async load() {
        this.show(await this.orm.silent.call("nightly.backup", "overview", []));
    }
    show(data) {
        const before = this.state.data?.kind;
        this.state.data = data;
        if (before && before !== data.kind) {
            this.env.bus.trigger("NIGHTLY-BACKUP:CHANGED"); // the mark in the top bar looks again
        }
        browser.clearTimeout(this.timer);
        this.timer = browser.setTimeout(() => this.load().catch(() => this.show(this.data)), data.kind === "busy" ? SOON : LATER);
    }

    // ------------------------------------------------------------ words
    day(iso) {
        return DateTime.fromISO(iso).toLocaleString({ weekday: "short", month: "short", day: "numeric" });
    }
    time(iso) {
        return DateTime.fromISO(iso).toLocaleString(DateTime.TIME_SIMPLE);
    }
    ago(iso) {
        const moment = DateTime.fromISO(iso);
        return DateTime.now().diff(moment, "minutes").minutes < 1 ? _t("Just now") : moment.toRelative();
    }
    get late() {
        return DateTime.now().diff(DateTime.fromISO(this.data.last.started), "hours").hours > 27; // a night, and some hours for a big one
    }
    fromNow(iso) {
        return DateTime.fromISO(iso).toRelative({ round: true });
    }
    calendar(iso) {
        const day = DateTime.fromISO(iso).toRelativeCalendar({ unit: "days" }); // without the unit, tomorrow is "next month" on the last day of a month
        return _t("%(day)s at %(time)s", { day, time: this.time(iso) });
    }
    number(value) {
        return value.toLocaleString();
    }
    nightTitle(night) {
        const words = { good: _t("good"), failed: _t("didn't work"), missing: _t("no backup"), before: _t("before the first backup") };
        return `${this.day(night.day)}: ${words[night.state]}`;
    }
    get steps() {
        const { step, done } = this.state.data;
        const names = [["door", _t("Knock at the door")], ["database", _t("Send the database")], ["files", _t("Send the files")], ["reading", _t("Read everything back")]];
        const now = names.findIndex(([name]) => name === step);
        return names.map(([name, text], index) => ({ name, text, state: index < now ? "done" : index === now ? "now" : "next", size: index === now && done > 1000 ? size(done) : "" }));
    }
    get sheet() {
        const { sheet, failed } = this.data;
        return sheet !== "saved" && failed ? "later" : sheet || "none"; // nobody should save a key that doesn't work
    }
    get tried() {
        const line = this.data.lines.find((one) => one.trial);
        return line && _t("On %(day)s, the backup from %(when)s came back. Every record and every file was there.", { day: this.day(line.tried), when: `${this.day(line.started)}, ${this.time(line.started)}` });
    }
    get counted() {
        const count = (state) => this.data.nights.filter((night) => night.state === state).length;
        const [good, bad] = [count("good"), count("missing") + count("failed")];
        return bad ? _t("%(good)s good, %(bad)s missing", { good, bad }) : _t("%s good, none missing", good);
    }
    about(line) {
        if (line.problem) {
            return line.problem;
        }
        const words = line.trial ? _t("Tried out, everything came back") : this.ago(line.started);
        return line.missing ? _t("%(words)s, without %(number)s missing files", { words, number: this.number(line.missing) }) : words;
    }
    get lines() {
        return this.state.all ? this.data.lines : this.data.lines.slice(0, FIRST);
    }

    // ------------------------------------------------------------ buttons
    async press(method) {
        if (this.state.busy) {
            return; // a second click before the first one is through
        }
        this.state.busy = true;
        try {
            this.show(await this.orm.call("nightly.backup", method, []));
        } finally {
            this.state.busy = false;
        }
    }
    tryItOut() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Try it out"),
            body: _t("The newest backup comes back as a database of its own, everything in it is compared, and that copy is deleted again. Nobody notices anything of it. It needs as much free room on the server as your database and your files."),
            confirmLabel: _t("Try it out"),
            confirm: () => this.press("try_it_out"),
            cancel: () => {},
        });
    }
    takeOver() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("This server takes over"),
            body: _t("Only if the other server is gone, or makes no backups any more. From now on, this one makes its backups in the same folder, and clears away what gets too old. If the other one is still there, it stops."),
            confirmLabel: _t("This server takes over"),
            confirm: () => this.press("take_over"),
            cancel: () => {},
        });
    }
    goOn() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Go on without these files"),
            body: _t("Older backups are cleared away again as usual, and after some time none of them has these files any more. If you want them back, bring them back first."),
            confirmLabel: _t("Go on without them"),
            confirm: () => this.press("go_on_without_them"),
            cancel: () => {},
        });
    }
    showAll() {
        this.state.all = true;
    }
    settings() {
        return this.action.doAction("nightly_backup.action_settings");
    }
    bringBack(line) {
        const { database, lines } = this.state.data;
        const title = _t("Bring back: %s", `${this.day(line.started)}, ${this.time(line.started)}`);
        this.dialog.add(BringBack, { database, line, title, newest: line.id === lines.find((one) => one.state === "good").id });
    }
    async saveSheet() {
        const { name, text } = await this.orm.call("nightly.backup", "emergency_sheet", []);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
        link.download = name;
        link.click();
        URL.revokeObjectURL(link.href);
        await this.load();
    }
}

registry.category("actions").add("nightly_backup.page", NightlyBackup);
