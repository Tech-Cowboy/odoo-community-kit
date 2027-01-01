from odoo import api, models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @api.model
    def lazy_session_info(self):
        """So that a running break counts at the top of the screen, also before anybody opens the clock."""
        answer = super().lazy_session_info()
        if employee := self.env.user.employee_id:
            answer["break_state"] = employee._break_state()
        return answer
