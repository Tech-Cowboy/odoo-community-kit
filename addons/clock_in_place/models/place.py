"""Workplaces: a point on the map, and how far around it still counts.

The phone says where it is, and how sure it is of that: "here, give or take 60 feet". Whether that counts is decided here, on the server.
"""
import re
from datetime import UTC
from math import asin, cos, radians, sin, sqrt
from urllib.parse import unquote_plus
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import ValidationError

EXACT = 150  # meters. A phone that is less sure than this only knows the neighborhood: exact location is off, or it is a computer.
FOOT = 0.3048  # meters
# Where the two numbers are in the address of a map. The pin comes first, because the middle of the map is only the middle of somebody's screen.
POINTS = [re.compile(rf"{before}(-?\d{{1,2}}\.\d+){between}(-?\d{{1,3}}\.\d+)") for before, between in (
    ("!3d", "!4d"),  # Google: the place that was clicked
    ("[?&]mlat=", "&mlon="),  # OpenStreetMap: the marker
    ("[?&](?:q|query|destination|coordinate)=", r"\s*,\s*"),  # Google and Apple: the point that a link is about
    ("", r"\s*[,;/ ]\s*"),  # the first two numbers, whatever they are
)]


class ClockPlace(models.Model):
    _name = "clock.place"
    _description = "Workplace"
    _order = "name, id"

    name = fields.Char(required=True)
    point = fields.Char("Coordinates", required=True, help="Two numbers, as maps on the internet show them: 39.828, -98.579")
    latitude = fields.Float(digits=(10, 7), compute="_compute_spot", store=True)
    longitude = fields.Float(digits=(10, 7), compute="_compute_spot", store=True)
    reach = fields.Integer("Counts up to", required=True, default=lambda self: 500 if self._default_unit() == "feet" else 150)
    unit = fields.Selection([("feet", "feet"), ("meters", "meters")], required=True, default=lambda self: self._default_unit())
    # A new Odoo has its company on UTC. Which day it is at work, and what the clock on the wall says there, comes from here.
    tz = fields.Selection(_tz_get, "Time zone", required=True, default=lambda self: self.env.user.tz or self.env.context.get("tz") or "UTC")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    @api.model
    def _default_unit(self):
        return "feet" if self.env.company.country_id.code in (False, "US") else "meters"

    @api.model
    def _read_point(self, text):
        """Two numbers with decimals, also out of the address of a map. None if there are none."""
        text = unquote_plus(text or "")
        found = next(filter(None, (point.search(text) for point in POINTS)), None)
        spot = found and (float(found[1]), float(found[2]))
        return spot if spot and abs(spot[0]) <= 90 and abs(spot[1]) <= 180 else None

    @api.depends("point")
    def _compute_spot(self):
        for place in self:
            place.latitude, place.longitude = self._read_point(place.point) or (0, 0)

    @api.constrains("point")
    def _check_point(self):
        for place in self:
            if not self._read_point(place.point):
                raise ValidationError(_("“%s” is not a point on the map. Stand at work and press “I'm here now”, or paste two numbers like 39.828, -98.579.", place.point))

    @api.constrains("reach", "unit")
    def _check_reach(self):
        for place in self:
            if place._reach_meters() < 30:
                raise ValidationError(_("Phones are not that exact, least of all indoors. Give people at least 100 feet or 30 meters."))

    def write(self, vals):
        """Odoo only checks before a change whose record it is. It has to be one of our own afterwards, too, or whoever sets the workplaces of
        one company could decide where the people of another one clock in."""
        done = super().write(vals)
        self.check_access("write")
        return done

    def _reach_meters(self):
        return self.reach * (FOOT if self.unit == "feet" else 1)

    def _meters_to(self, latitude, longitude):
        """How far from the middle of this workplace, as the crow flies."""
        north, east, to_north, to_east = map(radians, (self.latitude, self.longitude, latitude, longitude))
        half = sin((to_north - north) / 2) ** 2 + cos(north) * cos(to_north) * sin((to_east - east) / 2) ** 2
        return 2 * 6371000 * asin(min(1, sqrt(half)))

    def _in_words(self, meters):
        """Roughly: "40 feet", "1.8 miles", "600 meters", "2.9 km"."""
        if self.unit == "feet":
            feet, miles = meters / FOOT, meters / FOOT / 5280
            if feet < 1000:
                return _("%s feet", max(10, int(round(feet, -2 if feet >= 200 else -1))))
            return _("%s miles", f"{miles:,.0f}" if miles >= 10 else f"{miles:.1f}")
        if meters < 1000:
            return _("%s meters", max(5, int(round(meters, -1))))
        return _("%s km", f"{meters / 1000:,.0f}" if meters >= 10000 else f"{meters / 1000:.1f}")

    def _local(self, moment):
        """What the clock on the wall says there. In the database, times are UTC."""
        return moment.replace(tzinfo=UTC).astimezone(ZoneInfo(self.tz))

    def _judge(self, latitude, longitude, accuracy):
        """Does this position count at one of these workplaces? Returns the answer, the nearest workplace and how far it is.

        "here"   inside the circle, or so close to it that the phone may just be a little off
        "away"   even if the phone is as wrong as it says it may be, it is outside
        "rough"  could be here, could be a mile away. The phone has to look more closely first."""
        far = {place: place._meters_to(latitude, longitude) for place in self}
        nearest = min(self, key=lambda place: far[place] - place._reach_meters())
        if far[nearest] - accuracy > nearest._reach_meters():
            return "away", nearest, far[nearest]
        return ("rough" if accuracy > EXACT else "here"), nearest, far[nearest]

    @api.model
    def try_here(self, form, latitude, longitude, accuracy):
        """For "Does it work from here?" on the page of a workplace, with what the form says now, saved or not."""
        answer, place, meters = self.new({name: form[name] for name in ("point", "reach", "unit")})._judge(latitude, longitude, accuracy)
        return {"answer": answer, "far": place._in_words(meters), "sure": place._in_words(accuracy)}
