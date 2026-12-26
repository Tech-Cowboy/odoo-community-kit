"""The two pages of the practice payroll: the payroll itself, and the question whether Odoo may write into it."""
from datetime import date, timedelta
from html import escape
from time import time

STYLE = """
:root { --petrol: #155e6b; --cream: #f7f2e8; --amber: #fbe3c0; --ink: #22302f; --soft: #56666a; --line: #e2dccd; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--cream); color: var(--ink); font: 16px/1.5 system-ui, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
.practice { padding: .7rem 1.5rem; background: var(--amber); color: #3d2703; text-align: center; }
main { max-width: 960px; margin: 0 auto; padding: 1.8rem 1.5rem 3rem; }
h1 { margin: 0; font-size: 1.7rem; font-weight: 650; }
h1 + p { margin: .1rem 0 1.4rem; color: var(--soft); }
nav { display: flex; flex-wrap: wrap; gap: .5rem; margin-bottom: 1.2rem; }
nav a { padding: .45rem .95rem; border: 1px solid var(--line); border-radius: 2rem; background: #fff; color: var(--ink); text-decoration: none; }
nav a small { color: var(--soft); }
nav a.now { border-color: var(--petrol); background: var(--petrol); color: #fff; }
nav a.now small { color: #d5e6e8; }
section { padding: 1.3rem 1.5rem 1.5rem; border: 1px solid var(--line); border-radius: .8rem; background: #fff; }
h2 { display: flex; align-items: center; gap: .8rem; margin: 0 0 .2rem; font-size: 1.25rem; }
h2 span { padding: .1rem .7rem; border-radius: 1rem; background: var(--amber); color: #6b4208; font-size: .85rem; font-weight: 600; }
h2 span.run { background: #d8ebdd; color: #1d5a33; }
section > p { margin: 0 0 1rem; color: var(--soft); }
table { width: 100%; border-collapse: collapse; }
th { padding: .4rem .6rem; border-bottom: 2px solid var(--line); color: var(--soft); font-size: .9rem; font-weight: 600; text-align: left; }
td { padding: .6rem; border-bottom: 1px solid var(--line); }
td small { display: block; color: var(--soft); }
.number { text-align: right; font-variant-numeric: tabular-nums; }
td.number { font-size: 1.1rem; }
.none { color: #667173; }
.new { animation: new 9s ease-out; }
@keyframes new { 0%, 60% { background: var(--amber); font-weight: 700; } }
form { display: inline-block; margin-right: .5rem; }
button {
    min-height: 46px; margin-top: 1.2rem; padding: 0 1.4rem; border: 1px solid var(--petrol); border-radius: .5rem;
    background: var(--petrol); color: #fff; font: inherit; cursor: pointer;
}
button.light { background: #fff; color: var(--petrol); }
.allow { max-width: 560px; }
.allow ul { margin: 0 0 .5rem; padding-left: 1.2rem; }
@media (max-width: 600px) { main { padding: 1.2rem .8rem; } section { padding: 1rem .8rem; } td, th { padding: .5rem .3rem; } td.number { font-size: 1rem; } }
"""
WHAT = "<div class='practice'>This is a <b>practice payroll</b> for trying things out. It is not Gusto, and nobody gets paid from it.</div>"
# Look every second whether something came in, and then show it.
WATCH = """<script>setInterval(async () => {
    const now = await fetch("/version").then((answer) => answer.text(), () => VERSION);
    if (now !== VERSION) { location.reload(); }
}, 1000);</script>"""


def page(title, body):
    return f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>" \
           f"<title>{escape(title)}</title><link rel='icon' href='data:,'><style>{STYLE}</style></head><body>{WHAT}{body}</body></html>"


def days(first):
    last = first + timedelta(days=13)
    return f"{first:%b} {first.day} to {last:%b} {last.day}"


def rows_of(practice, first):
    """A line for every job. What came in a moment ago stands out."""
    hours, new = practice.hours_of(first), practice.changed if time() - practice.changed_on < 8 else ()
    for one in practice.on_payroll(first):
        name = escape(f"{one['first_name']} {one['last_name']}")
        for job in one["jobs"]:
            cells = "<td class='number none' colspan='3'>Salary, no hours needed</td>"
            if kinds := hours.get((one["uuid"], job["uuid"])):
                look = {kind: ("" if number else " none") + (" new" if (one["uuid"], job["uuid"], kind) in new else "") for kind, number in kinds.items()}
                cells = "".join(f"<td class='number{look[kind]}' data-kind='{kind}'>{number:.2f}</td>" for kind, number in kinds.items())
            yield f"<tr data-name='{name}'><td><b>{name}</b><small>{escape(job['title'])}</small></td>{cells}</tr>"


def payroll_page(practice, first=None):
    periods = practice.periods()
    first = next((one for one in periods if str(one) == first), periods[2])
    state = lambda one: "Run" if practice.is_run(one) else "Draft"
    tabs = "".join(f"<a href='/?first={one}'{' class=now' if one == first else ''}>{days(one)} <small>{state(one)}</small></a>" for one in periods[1:])
    payday = date.fromisoformat(practice.payroll(first)["check_date"])
    button = lambda where, words, look="": f"<form method='post' action='{where}'><input type='hidden' name='first' value='{first}'>" \
                                           f"<button class='{look}' name='go'>{words}</button></form>"
    below, note = "", "It was run. Its hours cannot be changed any more."
    if state(first) == "Draft":
        below, note = button("/run", "Run payroll"), "Nobody is paid until somebody runs it here."
    return page("Practice payroll", f"""<main><h1>Practice payroll</h1><p>{escape(practice.company['name'])}</p><nav>{tabs}</nav>
        <section><h2>{days(first)} <span class='{state(first).lower()}'>{state(first)}</span></h2><p>Payday {payday:%B} {payday.day}. {note}</p>
        <table><thead><tr><th>Name</th><th class='number'>Regular</th><th class='number'>Overtime</th><th class='number'>Double</th></tr></thead>
        <tbody>{''.join(rows_of(practice, first))}</tbody></table>{below}{button('/start-over', 'Start over', 'light')}</section></main>
        {WATCH.replace('VERSION', repr(str(practice.version + len(practice.run))))}""")


def allow_page(practice, asked):
    hidden = "".join(f"<input type='hidden' name='{name}' value='{escape(asked.get(name, ''))}'>" for name in ("redirect_uri", "state"))
    return page("Allow this?", f"""<main class='allow'><section><h2>Allow Odoo to connect?</h2><p>{escape(practice.company['name'])}</p>
        <ul><li>See who is on the payroll</li><li>Fill in hours in payrolls that are not run yet</li></ul>
        <p>The real Gusto asks for your email address and password here. This is only practice, so there is nothing to type.</p>
        <form method='post'>{hidden}<button name='choice' value='allow'>Allow</button>
        <button class='light' name='choice' value='no'>Not now</button></form></section></main>""")
