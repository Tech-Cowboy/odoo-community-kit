import { Component, proxy, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { TaskDialog } from "./dialogs";

/** The list that filled itself: under each other in the order of the days, and only one tap to tick something off. */
export class PlanTasks extends Component {
    static template = "event_plan.Tasks";
    props = useProps({ eventId: t.number(), data: t.object(), call: t.function(), busy: t.boolean() });

    setup() {
        this.action = useService("action");
        this.dialogs = useOwnedDialogs();
        this.state = proxy({ person: null, area: null, showDone: false });
    }

    get shown() {
        const { person, area } = this.state;
        return this.props.data.tasks.filter(
            (task) => (person === null || (person ? task.people.some(({ id }) => id === person) : !task.people.length)) && (area === null || task.area?.id === area)
        );
    }
    get groups() {
        const groups = [];
        for (const task of this.shown) {
            if (task.group === "done") {
                continue;
            }
            let group = groups.find(({ key }) => key === task.group);
            if (!group) {
                groups.push((group = { key: task.group, name: task.label, tasks: [] }));
            }
            group.tasks.push(task);
        }
        const rank = { late: 0, none: 3 };
        return groups.sort((a, b) => (rank[a.key] ?? 1) - (rank[b.key] ?? 1));
    }
    get done() {
        return this.shown.filter(({ done }) => done);
    }
    count(test) {
        return this.props.data.tasks.filter((task) => !task.done && test(task)).length;
    }
    get people() {
        const people = new Map(this.props.data.tasks.flatMap((task) => task.people).map((person) => [person.id, person]));
        const list = [...people.values()].map((person) => ({ ...person, count: this.count((task) => task.people.some(({ id }) => id === person.id)) }));
        const nobody = this.count((task) => !task.people.length);
        return this.withWork([...list.sort((a, b) => b.count - a.count), { id: 0, name: _t("Nobody yet"), count: nobody }], this.state.person);
    }
    get areas() {
        const areas = new Map(this.props.data.tasks.filter((task) => task.area).map((task) => [task.area.id, task.area]));
        const list = [...areas.values()].map((area) => ({ ...area, count: this.count((task) => task.area?.id === area.id) }));
        return this.withWork(list.sort((a, b) => a.name.localeCompare(b.name)), this.state.area);
    }
    /** Whoever has nothing left to do needs no button here, except if it is the one that is pressed. */
    withWork(list, chosen) {
        return list.filter(({ id, count }) => count || id === chosen);
    }
    initials(name) {
        return name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase();
    }

    tick(task) {
        this.props.call("tick", [task.id, !task.done]);
    }
    edit(task) {
        this.dialogs(TaskDialog, {
            task, begin: this.props.data.event.begin, people: this.props.data.people, areas: this.props.data.areas,
            save: (values) => this.props.call("save_task", [this.props.eventId, task.id, values]),
            remove: () => this.props.call("remove_task", [task.id]),
            open: () => this.action.doAction({ type: "ir.actions.act_window", res_model: "project.task", res_id: task.id, views: [[false, "form"]] }),
        });
    }
    add() {
        this.dialogs(TaskDialog, {
            begin: this.props.data.event.begin, people: this.props.data.people, areas: this.props.data.areas,
            save: (values) => this.props.call("save_task", [this.props.eventId, false, values]),
        });
    }
}
