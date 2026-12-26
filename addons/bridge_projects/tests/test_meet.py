from odoo.tests import BaseCase, tagged

from ..models.meet import changes, meet, tidy


@tagged("post_install", "-at_install")
class TestMeet(BaseCase):

    def test_whoever_changed_it(self):
        before = {"name": "A", "state": "open"}
        agreed = {"here": before, "there": before}
        us, them = meet({"name": "A", "state": "done"}, {"name": "B", "state": "open"}, agreed)
        self.assertEqual((us, them), ({"name": "B", "state": "done"}, {"name": "B", "state": "done"}))
        us, them = meet({"name": "Ours", "state": "open"}, {"name": "Theirs", "state": "open"}, agreed)
        self.assertEqual((us["name"], them["name"]), ("Ours", "Ours"), "both changed it: Community counts")

    def test_lists_are_added_up(self):
        agreed = {"here": {"tags": ["a", "b"]}, "there": {"tags": ["a", "b"]}}
        us, them = meet({"tags": ["b", "c"]}, {"tags": ["a", "b", "d"]}, agreed)
        self.assertEqual((us["tags"], them["tags"]), (["b", "c", "d"], ["b", "c", "d"]), "a was taken away here, c came here, d came there")

    def test_what_a_side_makes_of_it_is_no_change(self):
        """Each side tidied up the same text in its own way."""
        agreed = {"here": {"text": "<p>Hi</p>"}, "there": {"text": "<div>Hi</div>"}}
        us, them = meet({"text": "<p>Hi</p>"}, {"text": "<div>Hi</div>"}, agreed)
        self.assertEqual((us["text"], them["text"]), ("<p>Hi</p>", "<div>Hi</div>"))

    def test_a_start_after_the_deadline(self):
        agreed = dict.fromkeys(("here", "there"), {"start": "2027-01-05", "deadline": "2027-01-09"})
        us, them = meet({"start": "2027-01-08", "deadline": "2027-01-09"}, {"start": "2027-01-05", "deadline": "2027-01-06"}, agreed)
        self.assertEqual((us, them), ({"start": "2027-01-08", "deadline": "2027-01-09"},) * 2)

    def test_what_goes_along(self):
        before, after = {"stage": 1, "state": "open", "name": "A"}, {"stage": 2, "state": "open", "name": "A"}
        self.assertEqual(changes(before, after, {"stage": ("state",)}), {"stage": 2, "state": "open"})
        self.assertEqual(changes(before, {**before, "state": "done"}, {"stage": ("state",)}), {"state": "done"})

    def test_tidy(self):
        self.assertEqual(tidy('<p data-last-history-commits="7,8" class="x">Hi <a href="/odoo/1" data-oe-id="3">there</a></p>', "https://a.example/"),
                         '<p class="x">Hi <a href="https://a.example/odoo/1">there</a></p>')
        for empty in (False, "", "<p><br></p>", "<div> </div>"):
            self.assertEqual(tidy(empty), "")
        self.assertIn("<img", tidy('<p><img src="/web/image/3"></p>'))
