from odoo import fields


def check_ends(test, record, start, stop, earlier, later):
    """Pull the start of a bar, pull its end, and move it, each with the way back, like the page does. What nobody pulled has to stay."""
    names = (start, stop)

    def now():
        test.env.flush_all()
        test.env.invalidate_all()
        return [fields.Datetime.to_string(record[name]) or False if record._fields[name].type == "datetime" else fields.Date.to_string(record[name]) or False for name in names]

    had = now()
    for values in ({start: earlier}, {stop: later}, {start: earlier, stop: later}):
        before = record.timebar_change(values, keep=[name for name in names if name not in values])
        test.assertEqual(now(), [values.get(name, old) for name, old in zip(names, had)], f"{record.display_name}: {', '.join(values)}")
        record.write(before)
        test.assertEqual(now(), had, f"{record.display_name}: Undo after {', '.join(values)}")
