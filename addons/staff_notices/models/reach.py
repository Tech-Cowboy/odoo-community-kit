"""How a person can be reached: their language, their clock, their addresses, and at what hours a text may go out."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from babel.dates import format_skeleton, format_time

from odoo import _, models
from odoo.tools import babel_locale_parse

from .words import plain


class StaffNoticeReach(models.AbstractModel):
    _name = "staff.notice.reach"
    _description = "How to Reach Somebody"

    def _zone(self, *whose):
        """A new Odoo company is on UTC, whatever its address. UTC is therefore taken for "nobody has set it", and the next one is asked, in
        the order they are given: the person, the company, whoever wrote the notice. At last whoever is looking, and the administrator."""
        for one in (*whose, self.env.user, self.env.ref("base.user_admin", raise_if_not_found=False)):
            zone = one and one.sudo().tz
            if zone and zone != "UTC":
                return ZoneInfo(zone)
        return ZoneInfo("UTC")

    def _clock(self, when, zone, lang=None):
        """Mon, Dec 28, 3:10 PM, in the order and the words of the language."""
        if not when:
            return ""
        there, locale = when.replace(tzinfo=UTC).astimezone(zone), babel_locale_parse(lang or self.env.lang or "en_US")
        return f"{format_skeleton('MMMEd', there, locale=locale)}, {format_time(there, 'short', locale=locale)}"

    def _daytime(self, now, company, zone):
        """Now, or the next morning if it is too early or too late for a text. The hours are those on the wall, also in the two nights when
        the clocks change."""
        first, last = company.notice_text_from, company.notice_text_to
        there = now.replace(tzinfo=UTC).astimezone(zone)
        if first <= there.hour < last:
            return now
        day = there.date() + timedelta(days=there.hour >= last)
        return datetime.combine(day, time(first), zone).astimezone(UTC).replace(tzinfo=None)

    def _login_of(self, person):
        """Only a login that opens Odoo. One that is switched off doesn't, and one for the portal never gets to the pages of the staff."""
        login = person.user_id.sudo()
        return login if login.active and not login.share else login.browse()

    def _email_of(self, person):
        return (person.work_email or person.user_id.email or "").strip()

    def _number_of(self, person):
        """Only with a yes, and only with their own. A number in the employee file is no yes. Whoever has a login says it there, so what
        somebody else wrote down for them, or what was said with another login, doesn't count."""
        person = person.sudo()
        login = self._login_of(person)
        return person.notice_number if person.notice_yes_on and (not login or person.notice_yes_by_id == login) else False

    def _lang_of(self, person):
        """The language they have chosen in Odoo, or else the one in their employee file."""
        installed = {code for code, _name in self.env["res.lang"].get_installed()}
        return next((lang for lang in (person.user_id.lang, person.sudo().lang, self.env.lang) if lang in installed), "en_US")

    def _text(self, company, title, link):
        """Only the title: a text shows on a locked phone, where others can read it too."""
        return plain(_("%(company)s: %(title)s. Read and confirm: %(link)s", company=company.name, title=title.rstrip(". "), link=link))
