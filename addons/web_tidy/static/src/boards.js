import { onMounted, onPatched } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { scrollSymbol } from "@web/search/action_hook";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { KanbanArchParser } from "@web/views/kanban/kanban_arch_parser";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { KanbanHeader } from "@web/views/kanban/kanban_header";
import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";
import { english, inSentence, tidy } from "./tidy";

/**
 * Boards.
 *
 *  - Every board of records with activities gets the bar of colors, also when its app didn't ask for one.
 *    The same where the bar of the app says little: in Maintenance it only knows "done" and "canceled", so the rest is gray.
 *  - The head of a column says in words what the colors are. A tap on a word shows only those cards, like a tap on the color.
 *  - On a phone the columns stand below each other, and a tap on a head folds the column.
 */

// ---- the bar ----

const ACTIVITIES = { fieldName: "activity_state", colors: { overdue: "danger", today: "warning", planned: "success" } };

/** The states that have no color on this board. Together they are the gray rest of the bar. */
function withoutColor({ fieldName, colors }, fields) {
    return (fields[fieldName]?.selection || []).filter(([value]) => !(value in colors));
}

patch(KanbanArchParser.prototype, {
    parse(xmlDoc, models, modelName) {
        const board = super.parse(...arguments);
        const { fields } = models[modelName];
        const own = board.progressAttributes;
        if (tidy && fields.activity_state && (!own || withoutColor(own, fields).length > 1)) {
            board.progressAttributes = { sumField: false, ...own, ...ACTIVITIES };
        }
        return board;
    },
});

// ---- the head of a column ----

/** One part of the bar in words: "late", "today", "planned", or the name of the state that this board counts. Odoo has a word for each, too. */
function partName(bar, progressAttributes, fields) {
    if (english && progressAttributes.fieldName === "activity_state") {
        return { overdue: _t("late"), today: _t("today"), planned: _t("planned") }[bar.value] || _t("no date");
    }
    if (!isRest(bar)) {
        return inSentence(String(bar.string));
    }
    // The rest has no name. But when only one state has no color, then that is what the rest is.
    const others = withoutColor(progressAttributes, fields);
    return others.length === 1 ? inSentence(others[0][1]) : english ? _t("other") : String(bar.string);
}

/** Odoo marks the gray rest with a symbol, where the others have the value of the field. */
const isRest = (bar) => typeof bar.value === "symbol";

/** The loud ones first: late before today, and what has no color last. The same order as in boards.scss. */
const LOUD = ["danger", "warning"];
const rank = (color) => (color === "300" ? 3 : LOUD.includes(color) ? LOUD.indexOf(color) : 2);

patch(KanbanHeader.prototype, {
    setup() {
        super.setup(...arguments);
        this.tidy = tidy;
    },

    /** What the column is made of. Only what is there: "0 late" says nothing. */
    get tidyParts() {
        const { list, progressBarState } = this.props;
        const { progressAttributes } = progressBarState;
        const { activeBar, bars } = this.progressBar;
        const parts = bars.filter((bar) => bar.count > 0).map((bar) => ({
            bar,
            active: bar.value === activeBar,
            color: bar.color,
            count: bar.count,
            name: partName(bar, progressAttributes, list.fields),
        }));
        parts.sort((one, other) => rank(one.color) - rank(other.color));
        // "7 no date" and "7 other" say nothing that the 7 behind the name doesn't say. "7 in progress" does.
        const onlyRest = parts.length === 1 && isRest(parts[0].bar) && withoutColor(progressAttributes, list.fields).length !== 1;
        return onlyRest ? [] : parts;
    },

    /** The number of cards behind the name, or "2 of 9" while only some of them are shown. */
    get tidyCount() {
        const { list } = this.props;
        const { count } = this.group;
        if (!tidy || list.model.useSampleModel) {
            return "";
        }
        const active = this.progressBar?.bars.find((bar) => bar.value === this.progressBar.activeBar);
        if (!active) {
            return String(count);
        }
        return english ? _t("%(shown)s of %(all)s", { shown: active.count, all: count }) : `${active.count} / ${count}`;
    },

    /** Boards without a sum repeat the number of cards at the right. Behind the name is enough. */
    get tidyNoWorth() {
        const { progressAttributes } = this.props.progressBarState;
        return !progressAttributes.sumField && [this.group.count, this.group.list.count].includes(this.groupAggregate.value);
    },

    tidyToggle() {
        return foldOnPhone(this.group, this.rootRef());
    },
});

// ---- phones ----

/** Folds or unfolds a column. When its head was stuck at the top, the page would now show some other column: go back to it. */
async function foldOnPhone(group, head) {
    if (group.model.useSampleModel) {
        return;
    }
    await group.toggle();
    requestAnimationFrame(() => {
        const column = head?.closest(".o_kanban_group");
        const page = column?.closest(".o_action, .modal-body");
        const above = page && column.getBoundingClientRect().top - page.getBoundingClientRect().top;
        if (above < 0) {
            // The search bar comes back when the page goes up, so leave room for it.
            page.scrollTop += above - (page.querySelector(":scope > .o_control_panel")?.offsetHeight || 0);
        }
    });
}

patch(KanbanRenderer.prototype, {
    async onGroupClick(group, ev) {
        const head = ev.target.closest(".o_kanban_header");
        if (tidy && this.uiService.isSmall && head && !ev.target.closest("button, a, .o_column_progress")) {
            return foldOnPhone(group, head);
        }
        return super.onGroupClick(...arguments);
    },

    getGroupClasses(group) {
        const names = super.getGroupClasses(...arguments);
        return tidy && this.uiService.isSmall && group.isFolded ? `${names} o_tidy_folded` : names;
    },
});

patch(KanbanController.prototype, {
    setup() {
        super.setup(...arguments);
        // Back from a card: be where you were. Odoo keeps the place of the page, but on a phone it only uses it for boards
        // without columns, because its columns scroll one by one.
        let place = tidy && this.uiService.isSmall && this.props.state?.[scrollSymbol]?.root?.top;
        const goBack = () => {
            if (place && this.model.isReady() && this.model.root.isGrouped) {
                this.rootRef().scrollTop = place;
                place = 0;
            }
        };
        onMounted(goBack);
        onPatched(goBack);
    },

    get className() {
        const names = super.className || "";
        return tidy && this.uiService.isSmall ? names.replace("o_action_delegate_scroll", "").trim() : names;
    },
});

// Odoo's search bar goes away when you scroll down and slides back in when you scroll up. The heads that are stuck at the top
// have to stay below it, so tell the styles how much of it is to be seen.
patch(ControlPanel.prototype, {
    setup() {
        super.setup(...arguments);
        onPatched(() => this.tidyPlace());
    },

    onScrollThrottled() {
        super.onScrollThrottled();
        this.tidyPlace();
    },

    tidyPlace() {
        const bar = this.root();
        if (tidy && bar && this.uiService.isSmall) {
            const seen = bar.classList.contains("o_mobile_sticky") ? bar.offsetHeight + (parseInt(bar.style.top) || 0) : 0;
            bar.parentElement.style.setProperty("--tidy-search-bar", `${seen}px`);
        }
    },
});
