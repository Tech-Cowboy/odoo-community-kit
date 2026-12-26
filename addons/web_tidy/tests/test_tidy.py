import re

from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import file_open, file_path
from odoo.tools.template_inheritance import apply_inheritance_specs

OURS = "web_tidy/static/src"


def outermost(text):
    """The selectors of the rules that are not inside another rule, one by one."""
    found, open_rules, now = [], [], ""
    for sign in text:
        if sign == "{":
            open_rules.append(now.strip())
            if len([rule for rule in open_rules if not rule.startswith("@")]) == 1 and not open_rules[-1].startswith("@"):
                found += [part.strip() for part in re.split(r",(?![^(]*\))", open_rules[-1])]
            now = ""
        elif sign == "}":
            open_rules.pop()
            now = ""
        elif sign == ";":
            now = ""
        else:
            now += sign
    return found


@tagged("post_install", "-at_install")
class TestSwitch(TransactionCase):
    """The switch belongs to the user, and to nobody else."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dana = new_test_user(cls.env, "dana", groups="base.group_user", name="Dana Whitlock")
        cls.owen = new_test_user(cls.env, "owen", groups="base.group_user", name="Owen Pryce")

    def test_on_from_the_start(self):
        self.assertTrue(self.dana.tidy_screens)
        self.assertTrue(self.env.ref("base.user_admin").tidy_screens, "users from before the install have it too")

    def test_everybody_changes_only_the_own_one(self):
        self.dana.with_user(self.dana).tidy_screens = False
        self.assertFalse(self.dana.tidy_screens)
        self.assertTrue(self.owen.tidy_screens)
        with self.assertRaises(AccessError):
            self.owen.with_user(self.dana).write({"tidy_screens": False})

    def test_an_administrator_changes_it_for_others(self):
        boss = new_test_user(self.env, "alex", groups="base.group_user,base.group_erp_manager", name="Alex Juniper")
        self.owen.with_user(boss).tidy_screens = False
        self.assertFalse(self.owen.tidy_screens)

    def test_stands_in_both_forms(self):
        for name in ("base.view_users_form_simple_modif", "base.view_users_form"):
            form = self.env["res.users"].with_user(self.env.ref("base.user_admin")).get_view(self.env.ref(name).id, "form")
            self.assertIn('name="tidy_screens"', form["arch"], name)


@tagged("post_install", "-at_install")
class TestPage(HttpCase):
    """The browser has to know the answer before it draws anything, so it comes with the page."""

    def test_page_brings_the_answer(self):
        dana = new_test_user(self.env, "dana", groups="base.group_user", name="Dana Whitlock")
        self.authenticate("dana", "dana")
        self.assertRegex(self.url_open("/odoo").text, r'"tidy_screens": ?true')
        dana.tidy_screens = False
        self.assertRegex(self.url_open("/odoo").text, r'"tidy_screens": ?false')


@tagged("post_install", "-at_install")
class TestFiles(TransactionCase):
    """What has to be true of the scripts and styles, so that they reach every board and "off" really means off."""

    def bundle(self):
        assets = self.env["ir.asset"]
        return [path for path, *_ in assets._get_asset_paths("web.assets_backend", assets._get_asset_params())]

    def test_all_files_are_loaded(self):
        paths = [path.lstrip("/") for path in self.bundle()]
        for name in ("tidy.js", "switch.js", "names.js", "boards.js", "boards.xml", "boards.scss", "cards.scss", "quiet.scss", "lists.scss", "forms.scss"):
            self.assertEqual(paths.count(f"{OURS}/{name}"), 1, name)

    def test_head_comes_before_the_heads_of_other_apps(self):
        """CRM, Project and others build their own column head on Odoo's. They only get our lines when those come first."""
        paths = [path.lstrip("/") for path in self.bundle()]
        head = paths.index("web/static/src/views/kanban/kanban_header.xml")
        self.assertEqual(paths[head + 1], f"{OURS}/boards.xml")

    def test_head_still_fits(self):
        """Our lines go into Odoo's own column head. If a new version of Odoo changes it, and one of our places is not found any more,
        then no board with columns opens, with the switch on or off. So hear it from a test, before the update."""
        def template(name, path):
            with file_open(path, "rb") as file:
                return etree.fromstring(file.read()).xpath("//t[@t-name=$name]", name=name)[0]
        ours = list(template("web_tidy.KanbanHeader", f"{OURS}/boards.xml"))
        head = apply_inheritance_specs(template("web.KanbanHeader", "web/static/src/views/kanban/kanban_header.xml"), ours)
        for name, times in (("o_tidy_fold", 1), ("o_tidy_count", 2), ("o_tidy_parts", 1)):
            self.assertEqual(len(head.xpath(f"//*[hasclass('{name}')]")), times, name)

    def test_styles_compile(self):
        bundle = self.env["ir.qweb"]._get_asset_bundle("web.assets_backend", css=True, js=False)
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors, "the styles have mistakes")
        self.assertIn(".o_tidy_part", css)
        self.assertIn(".o_tidy .o_kanban_renderer.o_kanban_grouped", css)

    def test_every_style_needs_the_switch(self):
        """Without the class on the page, no rule of ours may touch one of Odoo's screens."""
        for name in ("boards", "cards", "quiet", "lists", "forms"):
            with file_open(f"{OURS}/{name}.scss") as file:
                found = outermost(re.sub(r"//.*", "", file.read()))
            self.assertTrue(found, name)
            for selector in found:
                self.assertRegex(selector, r"^(\.o_tidy|:where\(\.o_tidy)", f"{name}.scss")

    def test_every_script_asks_the_switch(self):
        for name in ("names.js", "boards.js"):
            with file_open(f"{OURS}/{name}") as file:
                pieces = file.read().split("\npatch(")[1:]
            self.assertTrue(pieces, name)
            for piece in pieces:
                self.assertRegex(piece, r"\btidy\b", f"{name}: patch({piece[:40]}")

    def test_own_words_only_in_english(self):
        """There are no translations. Whoever works in French gets Odoo's own French words, and not a mix of both."""
        with file_open(f"{OURS}/names.js") as file:
            self.assertIn("if (!tidy || !english) {", file.read().split("\npatch(")[1])
        with file_open(f"{OURS}/boards.js") as file:
            for line in re.findall(r".*_t\(.*", file.read()):
                self.assertRegex(line, r"\benglish\b|overdue: _t", line.strip())

    def test_long_lists_stay_quick(self):
        """Everything transparent gets a layer of its own in the browser. In a list of 1,500 rows, a move of the mouse took twice as long."""
        with file_open(f"{OURS}/quiet.scss") as file:
            rows = file.read().split(".o_data_row:not(")[1]
        self.assertIn("visibility: hidden", rows)
        self.assertNotIn("opacity", rows)
        # Nothing hidden can take the focus, and then the arrow keys stop: so it is the picture in the button, never the button.
        self.assertRegex(rows, r"#\{\$tidy-quiet\} \{\s*&::before, i, \.o_status \{\s*visibility: hidden")

    def test_icon(self):
        self.assertTrue(file_path("web_tidy/static/description/icon.png"))
