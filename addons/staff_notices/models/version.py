"""What people read. The notice itself is only the manager's sheet of paper: when it is sent, its words are copied into a version, and people
see that one. So a change is seen by nobody before it is sent, and what somebody has confirmed stays the way it was."""
import io

from PIL import Image

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes
from odoo.tools.image import ImageProcess
from odoo.tools.mimetypes import guess_mimetype

WORDS = ("name", "body", "picture", "file")
LARGEST = 1600  # pixels: enough for a map or a photo of the gate, and quick to load in the parking lot


class StaffNoticeWords(models.AbstractModel):
    _name = "staff.notice.words"
    _description = "Words of a Notice"

    # The text is plain text on purpose. Whatever somebody pastes in, no code of another page gets onto the pages of the others.
    name = fields.Char("Title", required=True, translate=True)
    body = fields.Text("Text", translate=True)
    picture = fields.Image("Picture")
    file = fields.Binary("PDF")

    @api.constrains("name")
    def _check_name(self):
        """The page doesn't send a notice without one. But a program that talks to Odoo directly could leave it empty, or only in one language."""
        if any(not title.strip() for one in self for title in (one._get_stored_translations("name") or {"en_US": ""}).values()):
            raise UserError(_("Please write a title. It is the first thing people see, and in a text the only one."))

    @api.constrains("file")
    def _check_file(self):
        if any(one.file and guess_mimetype(one.file.content) != "application/pdf" for one in self):
            raise UserError(_("Only a PDF can be added here. Please save it as a PDF first."))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._with_small_picture(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._with_small_picture(vals))

    @api.model
    def _with_small_picture(self, vals):
        """A phone writes into a photo where it was taken. Everybody with the link would get that along with it, so the picture is drawn
        again: smaller, the right way up, and with nothing else in it."""
        picture = vals.get("picture") and self._fields["picture"].convert_to_cache(vals["picture"], self)
        if not picture or (self.env.su and self.env.context.get("notice_copy")):  # a copy went through here before, and every time takes something from a photo
            return vals
        photo = ImageProcess(picture.content)
        if not photo.image:  # a drawing (SVG) can hold programs, and Odoo doesn't open WebP on the server
            raise UserError(_("This picture can't be used here. Please take a photo, or save it as JPG or PNG."))
        photo.resize(LARGEST, LARGEST)
        drawn = photo.image.convert("RGBA")
        paper = Image.new("RGB", drawn.size, "white")  # what is see-through would turn black
        paper.paste(drawn, mask=drawn)
        out = io.BytesIO()
        paper.save(out, "JPEG", quality=85, optimize=True)
        return {**vals, "picture": BinaryBytes(out.getvalue(), filename="picture.jpg")}

    def _words(self):
        """To copy them, in every language they were written in."""
        self.ensure_one()
        return {"name": self._get_stored_translations("name"), "body": self._get_stored_translations("body") or False,
                "picture": self.picture or False, "file": self.file or False}

    def _says_the_same(self, other):
        """Whether nothing was changed, in no language."""
        one, two = self._words(), other._words()
        return all(one[name] == two[name] for name in ("name", "body")) and all((self[name].content or b"") == (other[name].content or b"") for name in ("picture", "file"))


class StaffNoticeVersion(models.Model):
    _name = "staff.notice.version"
    _inherit = "staff.notice.words"
    _description = "Version of a Notice"
    _order = "number desc"

    notice_id = fields.Many2one("staff.notice", "Notice", required=True, readonly=True, index=True, ondelete="cascade")
    number = fields.Integer("Version", required=True, readonly=True)
    written_by_id = fields.Many2one("res.users", "Written by", readonly=True, ondelete="set null")
    reader_ids = fields.One2many("staff.notice.reader", "version_id", "Who has read it", readonly=True)
    done = fields.Integer("Have read it", compute="_compute_done")

    _once = models.UniqueIndex("(notice_id, number)")

    @api.depends("reader_ids.read_on")
    def _compute_done(self):
        for version in self:
            version.done = len(version.sudo().reader_ids.filtered("read_on"))
