import { onMounted, onWillUnmount } from "@odoo/owl";
import { timeRange } from "./timebar_utils";

const FAR = 5; // pixels until a press becomes a drag
const EDGE = 48; // near the edge the page scrolls along
const HOLD = 350; // on a tablet, how long to hold a bar before it can be dragged

// Dragging of bars, of their ends and over empty cells. All of it is drawn by hand on top of the page, which only changes when something
// was let go: that keeps it quick with hundreds of bars.
export function useDragBars(renderer) {
    let active = null; // what is being dragged
    let ended = 0;
    let hover = null; // the cell under the pointer, with its "+"

    const box = () => renderer.root();
    const laneOf = (el) => el?.closest?.(".o_timebar_row:not(.o_group) .o_timebar_lane");
    const openLane = (el) => el?.closest?.(".o_timebar_row:not(.o_group, .o_closed) .o_timebar_lane"); // takes something in
    const rowOf = (lane) => renderer.props.model.rows.find((row) => row.id === lane.parentElement.dataset.row);
    const make = (name, parent) => parent.appendChild(Object.assign(document.createElement("div"), { className: name }));
    const put = (el, at) => at && Object.assign(el.style, { insetInlineStart: `${at.left}%`, width: `${at.width}%` });
    const shareAt = (lane, x) => {
        const rect = lane.getBoundingClientRect();
        return ((renderer.way > 0 ? x - rect.left : rect.right - x) / rect.width) * 100;
    };

    function barOf(el) {
        const bar = el.closest(".o_timebar_bar");
        if (!bar) {
            return null;
        }
        const row = rowOf(laneOf(bar));
        const id = Number(bar.dataset.key.split("|").pop());
        return { bar, row, record: row.records.find((record) => record.id === id) };
    }
    function say(text, ev) {
        active.note ||= make("o_timebar_note", document.body);
        active.note.textContent = text;
        Object.assign(active.note.style, { left: `${Math.min(ev.clientX + 14, window.innerWidth - 240)}px`, top: `${ev.clientY + 18}px` });
    }
    function when(start, stop) {
        const { model } = renderer.props;
        const last = stop.minus({ milliseconds: 1 });
        const isDate = model.fields[model.archInfo.stop].type === "date";
        const day = start.hasSame(last, "day") ? start.toFormat("ccc, LLL d") : `${start.toFormat("ccc, LLL d")} – ${last.toFormat("ccc, LLL d")}`;
        return isDate || !model.archInfo.clock || !start.hasSame(last, "day") ? day : `${day}, ${timeRange(start, stop)}`;
    }

    // ---- cells ------------------------------------------------------------------------------------------------------------------------
    const columnAt = (lane, x) => {
        const share = shareAt(lane, x);
        return renderer.columns.find((column) => share >= column.left && share < column.left + column.width);
    };
    function showCell(ev) {
        const lane = renderer.props.canCreate && !active && ev.pointerType !== "touch" && !ev.target.closest(".o_timebar_bar, .o_timebar_extra") && openLane(ev.target);
        const column = lane && columnAt(lane, ev.clientX);
        if (!column) {
            return leaveCell();
        }
        if (!hover || hover.lane !== lane || hover.column.start.valueOf() !== column.start.valueOf()) {
            leaveCell();
            hover = { lane, column, el: make("o_timebar_plus", lane) };
            put(hover.el, column);
        }
    }
    function leaveCell() {
        hover?.el.remove();
        hover = null;
    }
    // New records get the usual hours of the day, in the view of a day the hour that was pressed.
    function timesOf(first, last) {
        const { from, until } = renderer.props.archInfo.hours;
        if (renderer.scale === "day") {
            return first === last ? [first.start, first.start.plus({ hours: 1 })] : [first.start, last.stop];
        }
        const { model, archInfo } = renderer.props;
        const isDate = model.fields[archInfo.stop].type === "date";
        const day = last.stop.minus({ days: 1 });
        return isDate ? [first.start, last.stop] : [first.start.plus({ hours: from }), (["quarter", "year"].includes(renderer.scale) && first === last ? first.start : day).plus({ hours: until })];
    }

    // ---- start, move, end ---------------------------------------------------------------------------------------------------------------
    function down(ev) {
        if (ev.button || active) {
            return;
        }
        const found = barOf(ev.target);
        if (found?.record) {
            if (!renderer.props.canEdit || renderer.ui.isSmall) {
                return;
            }
            const grip = ev.target.closest(".o_timebar_grip");
            active = { ...found, kind: grip ? (grip.classList.contains("o_start") ? "start" : "stop") : "move", x: ev.clientX, y: ev.clientY, scroll: box().scrollLeft };
            if (ev.pointerType === "touch") {
                active.waits = setTimeout(() => active && begin(ev), HOLD);
            }
        } else if (openLane(ev.target) && renderer.props.canCreate && !ev.target.closest(".o_timebar_extra")) {
            const lane = openLane(ev.target);
            active = { kind: "new", lane, row: rowOf(lane), x: ev.clientX, y: ev.clientY, scroll: box().scrollLeft, first: columnAt(lane, ev.clientX), touch: ev.pointerType === "touch" };
            active.last = active.first;
        }
    }
    function begin(ev) {
        leaveCell();
        active.on = true;
        box().classList.add("o_dragging");
        if (active.kind === "new") {
            active.place = make("o_timebar_place", active.lane);
        } else {
            active.lane = active.bar.closest(".o_timebar_lane");
            active.bar.classList.add("o_lifted");
            active.place = make("o_timebar_place", active.lane);
            active.place.style.top = active.bar.style.top;
            active.place.style.height = `${active.bar.offsetHeight}px`;
            active.to = active.row;
            active.grip = shareAt(active.lane, active.x);
        }
        scroll();
        move(ev);
    }
    function move(ev) {
        if (!active) {
            return showCell(ev);
        }
        const far = Math.abs(ev.clientX - active.x) + Math.abs(ev.clientY - active.y) > FAR;
        if (!active.on) {
            if (active.waits || (active.touch && far)) {
                far && stop(); // a finger that moves is scrolling
                return;
            }
            return far && begin(ev);
        }
        ev.preventDefault();
        active.ev = ev;
        const { model } = renderer.props;
        const width = active.lane.offsetWidth;
        const share = (renderer.way * (ev.clientX - active.x + box().scrollLeft - active.scroll)) / width;
        if (active.kind === "new") {
            active.last = columnAt(active.lane, ev.clientX) || active.last;
            const [first, last] = active.first.start <= active.last.start ? [active.first, active.last] : [active.last, active.first];
            put(active.place, { left: first.left, width: last.left + last.width - first.left });
            active.times = timesOf(first, last);
            return say(when(...active.times), ev);
        }
        const { record } = active;
        let { start, stop: end } = record;
        if (active.kind === "move") {
            Object.assign(active.bar.style, { transform: `translate(${ev.clientX - active.x + box().scrollLeft - active.scroll}px, ${ev.clientY - active.y + box().scrollTop - (active.top ??= box().scrollTop)}px)` });
            const under = laneOf(document.elementsFromPoint(ev.clientX, ev.clientY).find((el) => laneOf(el)));
            const lane = under === active.lane ? under : openLane(under);
            if (lane && model.canMoveRows && lane !== active.place.parentElement) {
                lane.appendChild(active.place);
                active.to = rowOf(lane);
                active.place.style.top = lane === active.lane ? active.bar.style.top : "4px";
            }
            if (model.canMoveInTime) {
                const by = renderer.steps(start, share, { grip: active.grip });
                [start, end] = [start.plus(by), end.plus(by)];
            }
        } else if (active.kind === "start") {
            start = start.plus(renderer.steps(start, share));
            start = start < end ? start : renderer.scale === "day" ? end.minus({ minutes: 15 }) : start.minus({ days: Math.ceil(start.diff(end, "days").days) || 1 });
        } else {
            end = end.plus(renderer.steps(end, share, { late: true }));
            end = end > start ? end : renderer.scale === "day" ? start.plus({ minutes: 15 }) : end.plus({ days: Math.ceil(start.diff(end, "days").days) || 1 });
        }
        Object.assign(active, { start, end });
        put(active.place, renderer.place(start, end));
        say(when(active.kind === "start" || record.values[model.archInfo.start] ? start : end.minus({ milliseconds: 1 }).startOf("day"), end) + (active.to && active.to.id !== active.row.id ? ` · ${active.to.name}` : ""), ev);
    }
    function scroll() {
        if (!active?.on) {
            return;
        }
        const { ev } = active;
        const el = box();
        if (ev && el) {
            const rect = el.getBoundingClientRect();
            const names = el.querySelector(".o_timebar_corner").offsetWidth;
            const by = (low, high) => (low < EDGE ? -Math.ceil((EDGE - low) / 4) : high < EDGE ? Math.ceil((EDGE - high) / 4) : 0);
            const [onLeft, onRight] = renderer.way > 0 ? [names, 0] : [0, names]; // the names stand where the days begin
            const [x, y] = [by(ev.clientX - rect.left - onLeft, rect.right - onRight - ev.clientX), by(ev.clientY - rect.top - 30, rect.bottom - ev.clientY)];
            const before = [el.scrollLeft, el.scrollTop];
            el.scrollBy(x, y);
            if (before[0] !== el.scrollLeft || before[1] !== el.scrollTop) {
                move(ev);
            }
        }
        requestAnimationFrame(scroll);
    }
    function stop() {
        const was = active;
        active = null;
        if (!was) {
            return null;
        }
        clearTimeout(was.waits);
        was.place?.remove();
        was.note?.remove();
        was.bar?.classList.remove("o_lifted");
        was.bar?.style.removeProperty("transform");
        box()?.classList.remove("o_dragging");
        if (was.on) {
            ended = Date.now();
        }
        return was;
    }
    function up(ev) {
        const was = stop();
        if (!was) {
            return;
        }
        if (was.kind === "new") {
            if (was.on) {
                renderer.props.onCreate(was.row, ...was.times);
            } else if (was.first && Math.abs(ev.clientX - was.x) + Math.abs(ev.clientY - was.y) <= FAR) {
                leaveCell();
                renderer.props.onCreate(was.row, ...timesOf(was.first, was.first));
            }
        } else if (was.on && was.start && (!was.start.equals(was.record.start) || !was.end.equals(was.record.stop) || was.to.id !== was.row.id)) {
            renderer.props.onChange({ record: was.record, kind: was.kind, start: was.start, stop: was.end, from: was.row, to: was.to });
        }
    }
    const escape = (ev) => {
        if (ev.key === "Escape" && active) {
            ev.stopPropagation();
            stop();
        }
    };

    const listeners = [
        [() => box(), "pointerdown", down],
        [() => box(), "pointerleave", () => active || leaveCell()],
        [() => window, "pointermove", (ev) => (active || box()?.contains(ev.target)) && move(ev)],
        [() => window, "pointerup", up],
        [() => window, "pointercancel", stop],
        [() => window, "keydown", escape, { capture: true }],
    ];
    let added = [];
    onMounted(() => {
        added = listeners.map(([target, ...rest]) => [target(), ...rest]);
        added.forEach(([target, ...rest]) => target.addEventListener(...rest));
    });
    onWillUnmount(() => {
        stop();
        leaveCell();
        added.forEach(([target, ...rest]) => target.removeEventListener(...rest));
    });
    // The click that comes after letting go is not a press on the bar.
    return { isDragging: () => Boolean(active?.on) || Date.now() - ended < 80 };
}
