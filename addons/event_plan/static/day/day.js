/* The page for the day. No framework and nothing from other places: it has to open with one bar of signal behind a greenhouse.
   Everything that people wrote goes onto the page as text (textContent), never as HTML. */
(() => {
    "use strict";
    const find = (id) => document.getElementById(id);
    find("print")?.addEventListener("click", () => window.print());
    const page = find("page");
    if (!page?.dataset.key) {
        return;
    }

    const words = Object.fromEntries([...document.querySelectorAll("[data-word]")].map((word) => [word.dataset.word, word.textContent]));
    const say = (word, values = {}) => words[word].replace(/\{(\w+)\}/g, (_all, name) => values[name]);
    const SOON = 12 * 3600;

    let day = JSON.parse(find("day").textContent);
    let clockIsOff = day.now - Date.now() / 1000; // the phone's clock may be wrong, the server's isn't
    let moved = new Map(); // lines whose time changed while the page was open, with the time they had
    let newsUntil = 0;
    let offline = false;
    let drawn = "";
    let mine = remembered();

    const now = () => Date.now() / 1000 + clockIsOff;

    function remembered() {
        try {
            return localStorage.getItem("event-day-" + page.dataset.key) || "";
        } catch {
            return ""; // a browser in private mode remembers nothing, the page works anyway
        }
    }

    function remember(name) {
        mine = name;
        try {
            localStorage.setItem("event-day-" + page.dataset.key, name);
        } catch {
            // see above
        }
        draw();
    }

    /** One element with a class, text and children. */
    function make(tag, className, ...inside) {
        const element = document.createElement(tag);
        if (className) {
            element.className = className;
        }
        element.append(...inside.filter((part) => part || part === 0));
        return element;
    }

    const isFor = (line, name) => line.who.includes(name) || line.who.includes(day.everybody);

    const people = () => [...new Set(day.lines.flatMap((line) => line.who))].filter((name) => name !== day.everybody);

    /** The same line before and after a change: it has no number on this page, so its words have to do. */
    function named(lines) {
        const seen = {};
        return new Map(
            lines.map((line) => {
                const words = [line.name, line.place, ...line.who].join("|");
                seen[words] = (seen[words] || 0) + 1;
                return [words + "|" + seen[words], line];
            })
        );
    }

    function whereAndWho(line) {
        const parts = [line.who.join(", "), line.place].filter(Boolean);
        return parts.length ? make("p", "more", parts.join(" · ")) : "";
    }

    function inWords(seconds) {
        const minutes = Math.max(1, Math.ceil(seconds / 60));
        return minutes < 60 ? say("in_minutes", { n: minutes }) : say("in_hours", { h: Math.floor(minutes / 60), m: minutes % 60 });
    }

    function cardNow(line, also) {
        const left = Math.max(1, Math.ceil((line.to - now()) / 60));
        const bar = make("i");
        bar.style.setProperty("width", Math.min(100, Math.max(3, ((now() - line.from) / (line.to - line.from)) * 100)) + "%");
        const label = make("p", "label", make("span", "", also ? say("also") : say("now")), make("span", "left", say("left", { n: left })));
        const card = make("article", also ? "card now also" : "card now", label, make("h2", "", line.name), whereAndWho(line), line.note && make("p", "note", line.note));
        if (!also) {
            card.append(make("div", "bar", bar));
        }
        return card;
    }

    function cardNext(line, first, before) {
        const when = make("span", before ? "moved" : "", say("next") + " · ", before && make("s", "", before), make("b", "", line.time));
        const label = make("p", "label", when, first && make("span", "pill", inWords(line.from - now())));
        return make("article", "card next", label, make("h2", "", line.name), whereAndWho(line), line.note && make("p", "note", line.note));
    }

    function row(line, before) {
        const time = make("time", "", make("b", "", line.time));
        if (before) {
            time.prepend(make("s", "", before));
        }
        const length = line.until ? say("until") + " " + line.until : "";
        const inside = make("div", "", make("strong", "", line.name), whereAndWho(line), length && make("p", "more", length), line.note && make("p", "note", line.note));
        return make("li", before ? "moved" : "", time, inside);
    }

    function list(lines, marks) {
        const parts = [];
        let heading = null;
        for (const [key, line] of lines) {
            if (line.day !== heading) {
                heading = line.day;
                if (heading) {
                    parts.push(make("h3", "", heading));
                }
                parts.push(make("ol"));
            }
            parts.at(-1).append(row(line, marks && moved.get(key)));
        }
        return parts;
    }

    function drawPeople() {
        const names = people();
        if (mine && !names.includes(mine)) {
            mine = "";
        }
        const nav = find("people");
        nav.hidden = !names.length;
        find("whose").hidden = !names.length || Boolean(mine);
        nav.replaceChildren(
            ...["", ...names].map((name) => {
                const button = make("button", "", name || say("everything"));
                button.type = "button";
                button.setAttribute("aria-pressed", String(name === mine));
                button.addEventListener("click", () => remember(name));
                return button;
            })
        );
    }

    /** What there is to say about the day as a whole: cancelled, not yet, over, nothing planned. */
    function overall(lines, upcoming, on) {
        if (day.cancelled) {
            return make("p", "card big", say("cancelled"));
        }
        if (!lines.length) {
            return make("p", "empty", mine ? say("not_mine", { who: mine }) : say("empty"));
        }
        if (!on.length && upcoming.length && upcoming[0][1].from - now() > SOON) {
            const when = day.in_days > 1 ? say("days", { n: day.in_days }) : day.in_days === 1 ? say("tomorrow") : inWords(upcoming[0][1].from - now());
            return make("div", "card", make("p", "label", say("starts")), make("p", "big", when));
        }
        return !on.length && !upcoming.length ? make("p", "card big", say("done")) : "";
    }

    function draw() {
        const at = now();
        // What is on and what comes next, the server has said for the whole day. Here only the step that counts now is looked up.
        const step = day.steps.findLast(({ from }) => from <= at) || day.steps[0];
        const lines = [...named(day.lines)].map(([key, line], place) => [key, line, place]).filter(([, line]) => !mine || isFor(line, mine));
        const on = lines.filter(([, , place]) => step.on.includes(place)).reverse();
        const upcoming = lines.filter(([, , place]) => place >= step.next);
        const over = lines.filter(([, , place]) => place < step.next && !step.on.includes(place));
        const soon = upcoming.length && upcoming[0][1].from - at <= SOON ? upcoming.filter(([, line]) => line.from === upcoming[0][1].from) : [];
        const news = at < newsUntil;
        // Drawing again only when something is different: otherwise the list would jump under the finger.
        const picture = JSON.stringify([day, mine, offline, news, [...moved], step.from, Math.ceil(at / 60)]);
        if (picture === drawn) {
            return;
        }
        drawn = picture;
        const isOpen = page.querySelector("details")?.open;
        find("name").textContent = day.name;
        find("when").textContent = [day.day, day.place].filter(Boolean).join(" · ");
        drawPeople();
        find("news").hidden = !news;
        find("news").textContent = say("changed");
        find("now").replaceChildren(overall(lines, upcoming, on) || "", ...on.map(([, line], place) => cardNow(line, place > 0)));
        find("next").replaceChildren(...soon.map(([key, line], place) => cardNext(line, place === 0, moved.get(key))));
        const later = upcoming.slice(soon.length);
        const parts = later.length ? [on.length || soon.length ? make("h3", "", later[0][1].day ? "" : say("then")) : "", ...list(later, true)] : [];
        if (over.length) {
            const details = make("details", "", make("summary", "", say("over") + " (" + over.length + ")"), ...list(over, false));
            details.open = isOpen || false;
            parts.push(details);
        }
        find("then").replaceChildren(...parts.filter(Boolean));
        find("zone").hidden = -new Date().getTimezoneOffset() === day.zone_minutes;
        find("fresh").className = offline ? "offline" : "";
        find("fresh").textContent = say(offline ? "offline" : "fresh", { t: day.clock });
    }

    function take(fresh) {
        const before = named(day.lines);
        const changed = [...named(fresh.lines)].filter(([key, line]) => before.has(key) && before.get(key).from !== line.from);
        for (const [key] of changed) {
            const first = moved.get(key) || before.get(key).time;
            moved.set(key, first);
        }
        for (const [key, line] of named(fresh.lines)) {
            if (moved.get(key) === line.time) {
                moved.delete(key); // back to where it was
            }
        }
        if (changed.length) {
            newsUntil = fresh.now + 120;
        }
        day = fresh;
        clockIsOff = day.now - Date.now() / 1000;
    }

    let waiting = null;
    async function look() {
        clearTimeout(waiting);
        try {
            const answer = await fetch("/event-day/" + encodeURIComponent(page.dataset.key) + "/now", { cache: "no-store" });
            // Closed is only what Odoo itself calls so. While it restarts, whatever stands in front of it may say "not found" as well.
            if (answer.status === 404 && (await answer.json()).gone) {
                page.replaceChildren(make("section", "gone", make("h1", "", say("gone"))));
                return;
            }
            if (!answer.ok) {
                throw new Error(answer.status);
            }
            take(await answer.json());
            offline = false;
        } catch {
            offline = true; // the list stays, with a line that says from when it is
        }
        draw();
        waiting = setTimeout(look, day.lines.some((line) => Math.abs(line.from - now()) < SOON) ? 20000 : 300000);
    }

    draw();
    setInterval(() => document.contains(find("now")) && draw(), 5000);
    waiting = setTimeout(look, 20000);
    // Out of the pocket, a glance, back in: at that moment it has to be true.
    document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && document.contains(find("now")) && look());
    window.addEventListener("online", () => document.contains(find("now")) && look());
})();
