"""The word "Odoo" on the screens becomes your name.

Only in texts that come with the program, and only where the word means the program that people work in. Untouched stay: everything people
wrote, addresses, code, the name of the company that makes Odoo, and the names of its products."""
import re
import sys

from lxml import etree, html

from odoo.http import request
from odoo.orm import environments
from odoo.tools import translate
from odoo.tools.translate import code_translations, is_translatable_attrib

# "Odoo" stays when one of these comes next: then it's the company, something it sells, or a version of its program.
THEIRS = (r"S\.\s?A\b|SA\b|Inc\b|Enterprise|Community|Online|Studio|Apps?\b|Store|Mobile|MCP|IAP|In-App|Accounts?\b|Experience|Experts?\b|"
          r"Certifi|Proprietary|Partners?\b|[Ss]upport\b|\d")
# The browser gets the same rule, see words.js. The group is filled when it's the assistant.
WORD = rf"(?<![\w./\\-])(?:(Odoo[Bb]ot)\b|(?<!@)Odoo\b(?!\.\w)(?!\s*(?:{THEIRS})))"
FIND = re.compile(WORD)


def rename(text, brand):
    """A text that stands on its own. The word alone stays: it says who made the program, like in the box under Settings > About."""
    if not text or "Odoo" not in text or text.strip() == "Odoo":
        return text
    return FIND.sub(lambda found: brand["assistant"] if found[1] else brand["name"], text)


def mentions(source):
    return bool(source) and ("Odoo" in source or "odoo.com" in source)


def rename_view(source, brand):
    """The same in a screen or a page: in its texts and labels, never in its code."""
    if not mentions(source):
        return source
    root = etree.fromstring(source)
    _sign(root)
    _walk(root, brand)
    return etree.tostring(root, encoding="unicode")


def rename_html(source, brand):
    """The same in a piece of HTML, like the text of an email template or of an empty page."""
    if not source or "Odoo" not in source:
        return source
    root = html.fragment_fromstring(str(source), create_parent="div")
    _sign(root)
    _walk(root, brand)
    whole = etree.tostring(root, encoding="unicode", method="html")
    return type(source)(whole[len("<div>"):-len("</div>")])


def _walk(node, brand):
    if isinstance(node.tag, str) and node.tag not in ("script", "style") and node.get("t-translation") != "off":
        if node.tag != "attribute" or is_translatable_attrib(node.get("name"), node):
            node.text = rename(node.text, brand)
        for name, value in node.attrib.items():
            if name == "placeholder" and "odoo.com" in value:
                node.set(name, value.replace("odoo.com", "example.com"))  # the grey example in an empty field
            elif "Odoo" in value and is_translatable_attrib(name, node) and "{{" not in value and "#{" not in value:
                node.set(name, rename(value, brand))
        for child in node:
            _walk(child, brand)
    if node.getparent() is not None:
        node.tail = rename(node.tail, brand)


def _sign(root):
    """Links to odoo.com around nothing but the word or the logo.

    In the middle of a sentence ("Your company uses Odoo to ...") the link becomes the word. Else it's the signature under a page or an email
    ("Powered by Odoo"): that line goes. It would be wrong to put another name there."""
    for link in root.xpath("//a[contains(@href, 'odoo.com')]"):
        text = " ".join("".join(link.itertext()).split())
        logo = not text and link.xpath(".//img[contains(@src, 'logo')]")
        if not logo and not (text.endswith("Odoo") and len(text.split()) < 5):
            continue
        parent, before = link.getparent(), link.getprevious()
        after = link.tail or ""
        inside = text == "Odoo" and after.lstrip()[:1].isalpha()
        kept = " Odoo" + after if inside else after.lstrip(" .\n")
        if before is not None:
            before.tail = (before.tail or "").rstrip() + kept if inside else kept
        elif parent is not None:
            parent.text = (parent.text or "").rstrip() + kept if inside else kept
        if parent is not None:
            link.tail = None
            parent.remove(link)


# Texts in Python code
#
# Odoo looks all of them up with one function. It's wrapped here, in memory: no file of Odoo changes. The name goes in before the values
# are filled in, so a customer called "Odoo Fans" keeps that name.

_plain = translate.get_translation


def _brand_here():
    """The brand of the database that asks. The text itself doesn't say which one that is, so look at who called."""
    env = request.env if request else None
    frame = sys._getframe(2)
    while not isinstance(env, environments.Environment) and frame is not None:
        owner = frame.f_locals.get("self")
        env = owner if isinstance(owner, environments.Environment) else getattr(owner, "env", None)
        frame = frame.f_back
    return env["white.label"]._current() if env is not None and "white.label" in env.registry else False


def get_translation(module, lang, source, args):
    text = source if lang == "en_US" else code_translations.get_python_translations(module, lang).get(source, source)
    if "Odoo" in text:
        try:
            brand = _brand_here()
        except Exception:  # noqa: BLE001 - a name is never worth losing a message, least of all an error message
            brand = False
        if brand:
            names = {key: brand[key].replace("%", "%%") for key in ("name", "assistant")} if args else brand
            source = rename(text, names)
    return _plain(module, lang, source, args)


translate.get_translation = environments.get_translation = get_translation
