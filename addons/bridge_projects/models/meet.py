"""How two sides that both changed something come together again, and what a text needs before it travels. Nothing here knows Odoo's models."""
from lxml import etree, html


def meet(ours, theirs, agreed):
    """What our side should have, and what theirs should have.

    `agreed` holds what each side looked like when they last agreed. Whoever changed something since then gets their way; where both did, we do.
    Of tags and people, what was added or taken away on either side counts. The two sides are remembered apart, because each Odoo may store a
    thing in its own way (it tidies up a text, or puts a blocked task back to waiting). That must not look like a change, over and over again."""
    here, there = agreed.get("here") or {}, agreed.get("there") or {}
    for_us, for_them = {}, {}
    for name, value in theirs.items():
        mine = ours[name]
        if isinstance(value, list):
            mine, value, had, was = set(mine), set(value), set(here.get(name) or []), set(there.get(name) or [])
            for_us[name] = sorted((mine | (value - was)) - (was - value))
            for_them[name] = sorted((value | (mine - had)) - (had - mine))
        elif mine != here.get(name):
            for_us[name] = for_them[name] = mine
        elif value != there.get(name):
            for_us[name] = for_them[name] = value
        else:
            for_us[name], for_them[name] = mine, value
    for side in (for_us, for_them):
        # One side moved the start, the other the deadline, and now the start comes last. Then both of ours count.
        if side.get("start") and (not side["deadline"] or side["start"] > side["deadline"]):
            side.update(start=ours["start"], deadline=ours["deadline"])
    return for_us, for_them


def changes(before, after, along):
    """What has to be written. `along` says what goes along with what: whoever writes a stage has to write the state at the same time."""
    names = {name for name, value in after.items() if value != before[name]}
    names |= {other for name in names for other in along.get(name, ())}
    return {name: value for name, value in after.items() if name in names}


def tidy(text, address=""):
    """A text the way it travels: without the marks that only mean something on the side it was written on, and with full addresses for links
    and pictures. An empty text of the editor is the same as no text."""
    if not text or not str(text).strip():
        return ""
    body = html.fragment_fromstring(str(text), create_parent="div")
    for element in body.iter(etree.Element):
        for name in list(element.attrib):
            if name.startswith(("data-oe-", "data-last-history")):
                del element.attrib[name]
    if not body.text_content().strip() and not body.xpath(".//img|.//video|.//iframe|.//hr"):
        return ""
    if address:
        body.make_links_absolute(address.rstrip("/") + "/", resolve_base_href=False)
    inside = html.tostring(body, encoding="unicode")
    return inside[inside.index(">") + 1:inside.rindex("</div>")].strip()
