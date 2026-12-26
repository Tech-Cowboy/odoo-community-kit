from odoo import fields, models


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_projects_tag = fields.Char("Tag for the crew's projects", config_parameter="bridge_projects.tag", default="Crew")
    bridge_projects_done = fields.Char("Stage for finished tasks", config_parameter="bridge_projects.done")
