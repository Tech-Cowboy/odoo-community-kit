from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestPerson(Nursery):
    """Whose lead it is. Nobody's contact is ever written over with the details of somebody else."""

    def setUp(self):
        super().setUp()
        self.code = self.comes_in("Amara Boone")
        self.start()
        self.mine = self.lead(self.code).with_user(self.dana)
        self.amara = self.there.opportunities[self.code]["contactId"]
        self.before = dict(self.there.contacts[self.amara])
        self.hale = self.env["res.partner"].create({
            "name": "Hale Catering", "is_company": True, "email": "office@halecatering.example", "phone": "+13125550117"})

    def other(self, **values):
        return self.env["crm.lead"].create({"name": "One more", "team_id": self.mine.team_id.id, "type": "opportunity", **values})

    # ------------------------------------------------------------ another customer at the lead
    def test_another_customer_never_overwrites_the_contact(self):
        self.mine.write({"partner_id": self.hale.id, "expected_revenue": 2000})
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before, "Amara stays who she is")
        self.assertEqual(self.there.opportunities[self.code]["monetaryValue"], 2000, "Everything else goes along")
        self.assertTrue(self.mine.highlevel_late)
        self.assertIn("The customer here is Hale Catering, in GoHighLevel it is Amara Boone.", self.mine.highlevel_line)
        self.look()
        self.account.last_look = False
        self.trips.write({"state": "wait"})
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before, "Not with the next look either")
        self.assertEqual(len(self.there.contacts), 1)

    def test_another_customer_who_is_known_there(self):
        self.there.contact("Hale Catering", "office@halecatering.example", "+13125550117")
        self.mine.partner_id = self.hale
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before)
        self.assertIn("The customer here is Hale Catering, in GoHighLevel it is Amara Boone.", self.mine.highlevel_line)

    def test_another_customer_and_then_none(self):
        """Odoo leaves the email of the customer at the lead when the customer is taken off again. It still isn't Amara's."""
        self.mine.partner_id = self.hale
        self.mine.partner_id = False
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before)

    def test_the_contact_is_changed_there_too(self):
        """That puts it right: both sides say Hale Catering, and whatever is corrected from then on goes to that contact."""
        hale = self.there.contact("Hale Catering", "office@halecatering.example", "+13125550117")
        self.mine.partner_id = self.hale
        self.round()
        self.there.change(self.code, contactId=hale)
        self.look()
        self.assertEqual(self.mine.highlevel_contact, hale)
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.hale.phone = "+13125550118"
        self.mine.phone = "+13125550118"
        self.round()
        self.assertEqual(self.there.contacts[hale]["phone"], "+13125550118")
        self.assertEqual(self.there.contacts[self.amara], self.before)

    def test_the_old_customer_again(self):
        same = self.env["res.partner"].create({"name": "Amara Boone", "email": "amara@calder.example"})
        self.mine.partner_id = self.hale
        self.round()
        self.mine.partner_id = same
        self.mine.phone = "+13125550142"
        self.round()
        self.look()
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.assertEqual(self.there.contacts[self.amara]["email"], "amara@calder.example")
        self.assertEqual(self.there.contacts[self.amara]["name"], "Amara Boone")

    def test_two_people_with_one_name(self):
        """Without a phone number that both have, nobody can tell. The sentence says how they differ."""
        self.mine.partner_id = self.env["res.partner"].create({"name": "Amara Boone", "email": "boone@elsewhere.example"})
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before)
        self.assertIn("The customer here is Amara Boone, boone@elsewhere.example, in GoHighLevel it is Amara Boone, amara@calder.example.", self.mine.highlevel_line)
        self.there.contacts[self.amara]["email"] = "boone@elsewhere.example"  # the sentence says how to put it right
        self.look()
        self.accounts.look_now()
        self.mine.phone = "+13125550155"
        self.round()
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.assertEqual(self.there.contacts[self.amara]["phone"], "+13125550155")

    def test_a_customer_made_from_the_lead_is_the_same_person(self):
        self.mine.partner_id = self.env["res.partner"].create({"name": "Amara Boone", "email": "amara@calder.example", "phone": "+13125550142"})
        self.round()
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.mine.email_from = "amara.boone@calder.example"  # a typo is put right
        self.round()
        self.assertEqual(self.there.contacts[self.amara]["email"], "amara.boone@calder.example")

    def test_a_typo_in_everything(self):
        self.mine.write({"contact_name": "Amara Boon", "email_from": "a@calder.example", "phone": "+13125550100"})
        self.round()
        person = self.there.contacts[self.amara]
        self.assertEqual((person["name"], person["email"], person["phone"]), ("Amara Boon", "a@calder.example", "+13125550100"))

    # ------------------------------------------------------------ what changes there, and Odoo's own customers
    def test_a_change_there_leaves_the_customer_here_alone(self):
        customer = self.env["res.partner"].create({"name": "Amara Boone", "email": "amara@calder.example", "phone": "+13125550142"})
        self.mine.partner_id = customer
        self.round()
        self.there.contacts[self.amara].update(email="new@calder.example", phone="+13125550199")
        self.look()
        self.assertEqual((customer.email, customer.phone), ("amara@calder.example", "+13125550142"))
        self.assertIn("email new@calder.example", self.mine.message_ids[0].body)
        self.assertIn("not changed", self.mine.message_ids[0].body)
        self.assertFalse(self.asked("PATCH"), "And it doesn't go back over there")
        said = len(self.mine.message_ids)
        self.look()
        self.assertEqual(len(self.mine.message_ids), said, "Once is enough")

    def test_two_contacts_become_one_there(self):
        """After that the lead belongs to the one that is left. Its note and its follow-up stay, and what is written later finds the way."""
        self.there.task(self.amara, "Call Amara", "2027-01-08T15:00:00.000Z", self.dana_there)
        self.look()
        stays = self.there.contact("Amara Boone", "boone@calder.example")
        self.there.merge(stays, self.amara)
        self.look()
        self.assertEqual(self.mine.highlevel_contact, stays)
        self.assertEqual(self.mine.email_from, "boone@calder.example")
        [todo] = self.mine.activity_ids
        self.mine.message_post(body="She is home on Friday", message_type="comment", subtype_xmlid="mail.mt_note")
        self.mine.phone = "+13125550155"
        todo.with_user(self.dana).action_feedback()
        self.round()
        self.assertEqual(self.trips.filtered(lambda trip: trip.state != "done"), self.trips.browse())
        self.assertEqual(self.there.contacts[stays]["phone"], "+13125550155")
        self.assertEqual([task["completed"] for task in self.there.tasks.values()], [True])

    def test_merged_there_and_finished_in_the_same_moment(self):
        task = self.there.task(self.amara, "Call Amara", "2027-01-08T15:00:00.000Z", self.dana_there)
        self.look()
        todo = self.mine.activity_ids
        self.there.merge(self.there.contact("Amara Boone"), self.amara)
        self.there.tasks[task]["completed"] = True
        self.look()
        self.assertTrue(todo.exists(), "Done, and not gone")
        self.assertFalse(todo.active)

    def test_merged_there_before_odoo_has_looked(self):
        stays = self.there.contact("Amara Boone", "boone@calder.example")
        self.there.merge(stays, self.amara)
        self.mine.expected_revenue = 777
        self.mine.phone = "+13125550155"
        self.round()
        self.assertEqual(self.there.opportunities[self.code]["monetaryValue"], 777)
        self.assertEqual(self.mine.highlevel_contact, stays)
        self.assertEqual(self.there.contacts[stays]["email"], "boone@calder.example")

    # ------------------------------------------------------------ two people, one number
    def test_one_number_two_people(self):
        self.there.duplicates = True
        lead = self.other(contact_name="Ben Ortiz", email_from="ben@ortiz.example", phone="(312) 555-0142")
        self.round()
        self.assertEqual(self.there.contacts[self.amara], self.before)
        self.assertNotEqual(lead.highlevel_contact, self.amara)
        self.assertIn("this email or phone number already", lead.highlevel_line)

    def test_found_by_phone_and_the_rest_goes_along(self):
        contact = self.there.contact("Ben Ortiz", phone="+13125550143")
        lead = self.other(contact_name="Ben Ortiz", partner_name="Ortiz Tiles", email_from="ben@ortiz.example", phone="(312) 555-0143")
        self.round()
        self.assertEqual(lead.highlevel_contact, contact)
        person = self.there.contacts[contact]
        self.assertEqual((person["email"], person["companyName"]), ("ben@ortiz.example", "Ortiz Tiles"))
        self.look()
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
        self.assertEqual(lead.email_from, "ben@ortiz.example")

    # ------------------------------------------------------------ a single contact there has its name in two parts, a list has it in one
    def test_a_new_lead_gets_no_needless_line(self):
        for name in ("Ben Ortiz", "Nora", "Ludwig van der Berg"):
            lead = self.other(contact_name=name, partner_name="Ortiz Tiles", email_from=f"{name[:4].lower()}@ortiz.example")
            self.round()
            said = len(lead.message_ids)
            self.look()
            self.look()
            self.assertEqual(len(lead.message_ids), said, "Nobody changed anything")
            self.assertEqual((lead.contact_name, self.there.contacts[lead.highlevel_contact]["name"]), (name, name))
            self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
        self.assertFalse(self.asked("PATCH"), "And nothing is written twice")

    def test_another_name_for_somebody_who_is_there(self):
        """Neither side gives in without being asked, and the line says what is different."""
        lead = self.other(contact_name="Amy Boonstra", partner_name="Ortiz Tiles", email_from="amara@calder.example", phone="+13125550111")
        self.there.duplicates = True
        self.round()
        self.look()
        self.assertEqual(lead.highlevel_contact, self.amara)
        self.assertEqual((lead.contact_name, lead.phone), ("Amy Boonstra", "+13125550111"))
        there = self.there.contacts[self.amara]
        self.assertEqual(there, self.before, "Nothing of hers, and nothing that she lacks")
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel, except what is different there: contact Amara Boone, phone +13125550142")
        self.assertFalse(lead.highlevel_late)
        lead.write({"phone": "+13125550155", "expected_revenue": 300})
        self.round()
        self.assertEqual(there, self.before)
        self.assertEqual(self.there.opportunities[lead.highlevel_id]["monetaryValue"], 300)
        self.assertIn("The customer here is Amy Boonstra, in GoHighLevel it is Amara Boone.", lead.highlevel_line)
        lead.contact_name = "Amara Boone"
        self.round()
        self.assertEqual(there["phone"], "+13125550155", "One person after all")
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")

    def test_a_wrong_email_that_belongs_to_somebody(self):
        """Typed by mistake, and put right a moment later. The contact that was found with it stays as it is, and so does what it says here."""
        code = self.there.contact("Ben Calder", "ben@calder.example", "+13125550188", "Calder Farm")
        before = dict(self.there.contacts[code])
        lead = self.other(contact_name="Ben Ortiz", email_from="ben@calder.example")
        self.round()
        self.assertEqual(lead.highlevel_contact, code)
        self.assertEqual((lead.phone, lead.partner_name), (False, False), "Nothing of the other Ben")
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel, except what is different there: contact Ben Calder")
        for values in ({"email_from": "ben@ortiz.example"}, {"phone": "+13125550111", "partner_name": "Ortiz Tiles"}, {"contact_name": "Benjamin Ortiz"}):
            lead.write(values)
            self.round()
            self.look()
            self.assertEqual(self.there.contacts[code], before)
            self.assertIn("Ortiz, in GoHighLevel it is Ben Calder.", lead.highlevel_line)
            self.assertTrue(lead.highlevel_late)
        self.there.contacts[code]["phone"] = "+13125550189"
        self.look()
        self.assertEqual(lead.phone, "+13125550111", "Nor the other way round")
        ben = self.there.contact("Benjamin Ortiz", "ben@ortiz.example", "+13125550111")
        self.there.change(lead.highlevel_id, contactId=ben)
        self.look()
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel", "As the sentence says")
        lead.phone = "+13125550112"
        self.round()
        self.assertEqual(self.there.contacts[ben]["phone"], "+13125550112")

    def test_refused_because_of_a_wrong_email_and_put_right(self):
        """The contact from the first try was the wrong one, so it isn't used again. With and without more than one opportunity for a contact."""
        for name, several in (("Sam Oak", False), ("Tom Oak", True)):
            lead = self.other(contact_name=name, email_from="amara@calder.example")
            self.round()
            self.assertFalse(lead.highlevel_id)
            self.there.duplicates = several
            lead.email_from = f"{name[:3].lower()}@oak.example"
            self.round()
            self.assertEqual(self.there.contacts[lead.highlevel_contact]["name"], name)
            self.assertEqual(self.there.contacts[lead.highlevel_contact]["email"], lead.email_from)
            self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
            self.there.duplicates = False
        self.assertEqual(self.there.contacts[self.amara], self.before)
        self.assertEqual(len([one for one in self.there.opportunities.values() if one["contactId"] == self.amara]), 1)

    def test_somebody_else_is_chosen_there(self):
        """The customer here stays, and nothing about that one goes to the new contact. Not when the customer's own record changes either."""
        nora = self.env["res.partner"].create({"name": "Amara Boone", "email": "amara@calder.example", "phone": "+13125550142"})
        self.mine.partner_id = nora
        self.round()
        hugo = self.there.contact("Hugo Lindqvist", "hugo@lind.example", "+13125550163")
        before = dict(self.there.contacts[hugo])
        self.there.change(self.code, contactId=hugo)
        self.look()
        self.assertIn("not changed", self.mine.message_ids[0].body)
        self.assertIn("different there: contact Hugo Lindqvist", self.mine.highlevel_line)
        nora.phone = "+13125550172"
        self.look()
        self.mine.email_from = "amara.boone@calder.example"
        self.round()
        self.look()
        self.assertEqual(self.there.contacts[hugo], before)
        self.assertIn("The customer here is Amara Boone, in GoHighLevel it is Hugo Lindqvist.", self.mine.highlevel_line)
        self.assertEqual(self.there.contacts[self.amara], self.before)

    def test_two_people_with_one_email(self):
        karl = self.env["res.partner"].create({"name": "Karl Boone", "email": "amara@calder.example", "phone": "+13125550128"})
        self.mine.partner_id = karl
        self.round()
        self.look()
        self.assertEqual(self.there.contacts[self.amara], self.before)
        self.assertIn("The customer here is Karl Boone, in GoHighLevel it is Amara Boone.", self.mine.highlevel_line)

    def test_somebody_who_only_wrote_a_text(self):
        """A contact without a name. The customer with the same number gives it one, and somebody with another number doesn't."""
        for number, (phone, goes) in enumerate((("+13125550190", True), ("+13125550199", False))):
            contact = self.there.contact(phone=f"+1312555019{number}" if not goes else phone)
            code = self.there.opportunity(contact, self.yard, 0, f"Text {number}")
            self.look()
            self.lead(code).partner_id = self.env["res.partner"].create({"name": "Paula Reed", "phone": phone})
            self.round()
            self.assertEqual(self.there.contacts[contact]["name"], "Paula Reed" if goes else "")
            self.assertEqual(self.lead(code).highlevel_late, not goes)

    def test_linked_with_somebody_who_has_another_phone_there(self):
        """The same when a pipeline is brought over and a lead is here already."""
        here = self.other(contact_name="Grace Umber", partner_name="Cafe Ltd", email_from="grace@umber.example", phone="+13125550111", team_id=False)
        self.there.opportunity(self.there.contact("Grace Umber", "grace@umber.example", "+13125550182", "Corner Table Cafe"), self.shop, 0, "Herbs")
        self.accounts.start([self.yard["id"], self.shop["id"]])
        self.round()
        self.assertEqual(here.partner_name, "Cafe Ltd")
        self.assertIn("company Corner Table Cafe, phone +13125550182", here.highlevel_line)
        self.assertIn("name Herbs", here.highlevel_line)

    def test_what_odoo_lacks_comes_along(self):
        """Somebody types an email, and GoHighLevel knows the rest."""
        self.there.contact("Ben Ortiz", "ben@ortiz.example", "+13125550143", "Ortiz Tiles")
        lead = self.other(email_from="ben@ortiz.example")
        self.round()
        self.assertEqual((lead.contact_name, lead.partner_name, lead.phone), ("Ben Ortiz", "Ortiz Tiles", "+13125550143"))
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")

    def test_a_company_without_a_person(self):
        """The contact there needs some name, so it gets the one of the company. That is no difference."""
        lead = self.other(partner_name="Ortiz Tiles", email_from="office@ortiz.example")
        self.round()
        self.look()
        self.assertEqual(self.there.contacts[lead.highlevel_contact]["name"], "Ortiz Tiles")
        self.assertFalse(lead.contact_name)
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")

    def test_a_refused_lead_gets_nothing_that_belongs_to_another_one(self):
        """The account allows one opportunity for each contact and pipeline. What is written there belongs to the lead that is there."""
        second = self.other(name="Second for Amara", contact_name="Amara Boone", email_from="amara@calder.example")
        self.round()
        self.assertTrue(second.highlevel_late)
        self.assertFalse(second.highlevel_id)
        self.there.note(self.amara, "Wants native plants", self.dana_there)
        self.there.task(self.amara, "Call Amara", "2027-01-08T15:00:00.000Z", self.dana_there)
        self.look()
        self.assertIn("Wants native plants", self.mine.message_ids[0].body)
        self.assertEqual(self.mine.activity_ids.summary, "Call Amara")
        self.assertNotIn("native", " ".join(second.message_ids.mapped("body")))
        self.assertFalse(second.activity_ids)

    def test_an_address_the_way_a_mail_program_writes_it(self):
        lead = self.other(email_from='"Ben Ortiz" <Ben@ortiz.example>')
        self.round()
        self.assertEqual(self.there.contacts[lead.highlevel_contact]["email"], "ben@ortiz.example")
        self.assertEqual(lead.email_from, '"Ben Ortiz" <Ben@ortiz.example>', "Odoo keeps what it had")

    def test_it_broke_off_after_the_contact(self):
        """Without email and phone, nobody can find a contact again. So the second try takes the one that the first one made."""
        lead = self.other(contact_name="Nora Finch")
        self.trips.filtered(lambda trip: trip.number == lead.id).next_try = "2026-01-01 00:00:00"
        answer = self.there._add_opportunity
        self.there._add_opportunity = lambda **_all: (503, {"message": "Service Unavailable"})
        for _twice in range(2):
            self.accounts.look_now()
            self.round()
            self.assertFalse(lead.highlevel_id)
        self.there._add_opportunity = answer
        self.accounts.look_now()
        self.round()
        self.assertIn(lead.highlevel_id, self.there.opportunities)
        self.assertEqual([one["name"] for one in self.there.contacts.values()].count("Nora Finch"), 1)


@tagged("post_install", "-at_install")
class TestFits(Nursery):
    """Which lead here is the same as one there, when a pipeline is brought over for the first time."""

    def here(self, **values):
        return self.env["crm.lead"].create({"name": "Here before", "type": "opportunity", **values})

    def test_the_same_number_and_another_name(self):
        code = self.comes_in("Ivy Calder")
        lead = self.here(contact_name="Ben Ortiz", phone="(312) 555-0142")
        self.accounts.connect("made-up-key")
        seen = self.accounts.preview([self.yard["id"]])
        self.assertEqual((seen["joined"], seen["unclear"]), ([], ["Patio for Ivy Calder"]))
        self.start()
        self.assertFalse(lead.highlevel_id)
        self.assertFalse(lead.email_from)
        self.assertEqual(self.lead(code).contact_name, "Ivy Calder")

    def test_the_same_email_and_another_name(self):
        """A family with one address. Nobody can tell, so an administrator decides."""
        code = self.comes_in("June Albrecht", email="family@albrecht.example")
        lead = self.here(contact_name="Karl Albrecht", email_from="family@albrecht.example")
        self.start()
        self.assertFalse(lead.highlevel_id)
        self.assertEqual(self.lead(code).contact_name, "June Albrecht")

    def test_the_same_number_and_the_same_name(self):
        code = self.comes_in("Ivy Calder")
        lead = self.here(contact_name="Ivy calder", phone="(312) 555-0142")
        self.start()
        self.assertEqual(lead.highlevel_id, code)
        self.assertEqual(lead.email_from, "ivy@calder.example")

    def test_a_lead_that_nobody_has_looked_at_yet(self):
        """Odoo can keep new leads on a list of their own. One that is linked belongs into the pipeline."""
        code = self.comes_in("Ivy Calder")
        lead = self.here(contact_name="Ivy Calder", email_from="ivy@calder.example")
        lead.type = "lead"
        self.start()
        self.assertEqual((lead.highlevel_id, lead.type), (code, "opportunity"))
