"""The same lead, in the words of each side.

A stage has another number over there, so stages, sales teams, tags and reasons travel by name. People travel by the address they log in with.
What comes out of here are plain texts and numbers, so the two sides can be compared."""
from odoo import api, models
from odoo.tools import email_normalize
from odoo.tools.sql import escape_like_value

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

PLAIN = ["name", "contact_name", "partner_name", "email_from", "phone", "description", "priority", "expected_revenue", "date_deadline"]
NAMED = {"stage_id": "crm.stage", "team_id": "crm.team", "lost_reason_id": "crm.lost.reason"}
STAFF = "Staff: "  # a tag in Enterprise says who has a lead, if they have no login there


def status(active, won_status):
    return won_status if won_status in ("won", "lost") else "open" if active else "archived"


class Lead(models.Model):
    _inherit = "crm.lead"

    # ------------------------------------------------------------ reading
    def _bridge_ours(self):
        self.ensure_one()
        lead = self.with_context(lang=None)
        return {
            **{name: lead[name] or "" for name in PLAIN},
            **{name: lead[name].name or "" for name in NAMED},
            "date_deadline": str(lead.date_deadline or ""),
            "description": str(lead.description or ""),
            "tag_ids": sorted(lead.tag_ids.mapped("name")),
            "user_id": lead.user_id._bridge_address(),
            "status": status(lead.active, lead.won_status),
            "type": lead.type,
        }

    @api.model
    def _bridge_read(self, numbers=None, domain=None):
        """Leads of Enterprise. Asked by number, a lead that is gone is left out, and one the bridge user may not see is an error."""
        there = self.env["staff.bridge.enterprise"]
        fields = [*PLAIN, *NAMED, "tag_ids", "user_id", "type", "active", "won_status", "create_uid"]
        if numbers is not None:
            rows = there._ask("crm.lead", "read", ids=numbers, fields=fields)
        else:
            rows = there._ask("crm.lead", "search_read", domain=domain, fields=fields, context={"active_test": False})
        tags, people = {number for row in rows for number in row["tag_ids"]}, {row["user_id"][0] for row in rows if row["user_id"]}
        tags = {row["id"]: row["name"] for row in there._ask("crm.tag", "read", ids=sorted(tags), fields=["name"])} if tags else {}
        people = {row["id"]: row for row in there._ask("res.users", "read", ids=sorted(people), fields=["name", "email", "login"])} if people else {}
        found = []
        for row in rows:
            person = people.get(row["user_id"] and row["user_id"][0])
            staff = [number for number in row["tag_ids"] if tags[number].startswith(STAFF)]
            who = self._bridge_who(person) if person else tags[staff[0]] if staff else ""
            found.append({
                "number": row["id"],
                "made_by": row["create_uid"] and row["create_uid"][0],
                "with": person["name"] if person else "",
                "stage": row["stage_id"] and row["stage_id"][0],
                "tags": [number for number in row["tag_ids"] if number not in staff],
                "staff": staff,
                "values": {
                    **{name: row[name] or "" for name in PLAIN},
                    **{name: row[name][1] if row[name] else "" for name in NAMED},
                    "tag_ids": sorted(tags[number] for number in row["tag_ids"] if number not in staff),
                    "user_id": who,
                    "status": status(row["active"], row["won_status"]),
                    "type": row["type"],
                },
            })
        return found

    # ------------------------------------------------------------ Enterprise's words -> our records
    @api.model
    def _bridge_to_here(self, news, row):
        values = {name: news[name] or False for name in PLAIN if name in news}
        for name in ("team_id", "stage_id", "lost_reason_id"):
            if name in news:
                values[name] = self._bridge_here(NAMED[name], news[name], row["stage"]).id
        if "tag_ids" in news:
            values["tag_ids"] = [(6, 0, [self._bridge_here("crm.tag", tag).id for tag in news["tag_ids"]])]
        if "user_id" in news:
            person = self._bridge_login(news["user_id"])
            values.update(user_id=person.id, bridge_with=False if person else row["with"])
        if "type" in news:  # without "Leads" in the settings, Community shows opportunities only
            leads = self.env.ref("crm.group_use_lead") in self.env.ref("base.group_user").all_implied_ids
            values["type"] = news["type"] if leads else "opportunity"
        return values

    @api.model
    def _bridge_here(self, model, name, stage=False):
        """The one with this name. If there is none yet, it is made the way it is over there."""
        Named = self.env[model].with_context(lang=None)
        ours = [("company_id", "in", [False, self.env["res.users"]._bridge_company().id])] if "company_id" in Named._fields else []  # sales teams
        found = Named.search([("name", "=ilike", escape_like_value(name)), *ours], limit=1) if name else Named
        if found or not name:
            return found
        looks = {}
        if model == "crm.stage":
            [looks] = self.env["staff.bridge.enterprise"]._ask("crm.stage", "read", ids=[stage], fields=["sequence", "is_won", "fold"])
            looks.pop("id")
        return Named.create({"name": name, **looks})

    @api.model
    def _bridge_who(self, person):
        """The address of somebody over there. If they log in with one and write with another, it is the one that somebody here goes by."""
        login, email = (email_normalize(person[name] or "") for name in ("login", "email"))
        return next((one for one in (login, email) if self._bridge_login(one)), email or login or person["login"] or "")

    @api.model
    def _bridge_login(self, who):
        """Who that is here: by address, or by the name after "Staff:". Somebody in Enterprise can set that tag to hand over a lead."""
        users, named = self.env["res.users"], (who or "").startswith(STAFF)
        if not who:
            return users
        if named:
            same = [("name", "=ilike", escape_like_value(who[len(STAFF):].strip()))]
        else:
            same = ["|", ("email_normalized", "=", who), ("login", "=ilike", escape_like_value(who))]
        found = users.search([("share", "=", False), ("active", "=", True), ("company_ids", "in", users._bridge_company().id), *same])
        found = found.filtered(lambda user: named or user._bridge_address() == who)
        return found if len(found) == 1 else users

    # ------------------------------------------------------------ our words -> Enterprise's numbers
    def _bridge_to_there(self, news, row):
        """What to write over there, and what can't be written because it doesn't exist there."""
        values, missing = {name: news[name] or False for name in PLAIN if name in news}, []
        for name in ("team_id", "stage_id", "lost_reason_id"):
            if name in news:
                number = self._bridge_there(NAMED[name], news[name])
                if number is None:
                    missing.append(f"“{news[name]}”")
                else:
                    values[name] = number
        staff, tags = row["staff"], row["tags"]
        if "tag_ids" in news:
            tags = [self._bridge_there("crm.tag", tag) for tag in news["tag_ids"]]
        if "user_id" in news:
            values["user_id"] = self._bridge_login_there(news["user_id"])
            alone = self.user_id and not values["user_id"]
            staff = [self._bridge_there("crm.tag", STAFF + self.user_id.name)] if alone else []
        if sorted(tags + staff) != sorted(row["tags"] + row["staff"]):
            values["tag_ids"] = [(6, 0, tags + staff)]
        if self.type == "opportunity" and row["values"]["type"] == "lead" and {"type", "stage_id", "status"} & news.keys():
            values["type"] = "opportunity"  # somebody works on it here, so it is more than a lead there too
        return values, missing

    @api.model
    def _bridge_there(self, model, name):
        """The number of the one with this name. Making a stage takes more rights than changing a lead, so that may be refused: None."""
        if not name:
            return False
        there = self.env["staff.bridge.enterprise"]
        found = there._ask(model, "search", domain=[("name", "=ilike", escape_like_value(name))], limit=1)
        if found:
            return found[0]
        try:
            return there._ask(model, "create", vals_list=[{"name": name}])[0]
        except EnterpriseError as error:
            if "403" in str(error):
                return None
            raise

    @api.model
    def _bridge_login_there(self, who):
        """The number of whoever goes by this address over there. The login counts first, because an email address can be changed by everybody."""
        same = ["|", ("email_normalized", "=", who), ("login", "=ilike", escape_like_value(who))]
        found = who and self.env["staff.bridge.enterprise"]._ask("res.users", "search_read", domain=[("share", "=", False), *same], fields=["login"])
        return min(found, key=lambda row: email_normalize(row["login"] or "") != who)["id"] if found else False
