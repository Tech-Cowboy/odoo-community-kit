import requests

from odoo import models

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError


class Enterprise(models.AbstractModel):
    _inherit = "staff.bridge.enterprise"

    def _ask(self, model, method, **values):
        """One call to the JSON-2 API, for any model: POST /json/2/<model>/<method>"""
        url = f"{self._setting('url').rstrip('/')}/json/2/{model}/{method}"
        headers = {"Authorization": f"bearer {self._setting('key')}", "X-Odoo-Database": self._setting("db")}
        try:
            answer = requests.post(url, json=values, headers=headers, timeout=20)
        except requests.RequestException as error:
            raise EnterpriseError(f"Enterprise did not answer ({type(error).__name__}). Check the address.") from error
        if answer.status_code != 200:
            hint = {
                401: "the API key is wrong or has expired",
                403: f"the bridge user may not do this with {model}",
                404: f"there is no {model}. Is the app installed there?",
            }.get(answer.status_code, answer.text[:200])
            raise EnterpriseError(f"Enterprise said {answer.status_code}: {hint}")
        try:
            return answer.json()
        except ValueError as error:  # the address leads to some web page, for example the one of the company
            raise EnterpriseError("Enterprise did not answer (a web page came instead). Check the address.") from error

    def _me(self):
        """The number of the bridge user over there, to tell what the bridge made from what people made."""
        return self._ask("res.users", "context_get")["uid"]
