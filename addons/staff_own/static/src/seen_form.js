import { evaluateExpr } from "@web/core/py_js/py";
import { registry } from "@web/core/registry";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

// A button says in its context what was on the screen, so that nobody signs or approves what somebody has changed in the meantime. Odoo saves
// the form first and works the context out afterwards, with what is new by then. Here it is worked out before that.
export class SeenFormController extends FormController {
    async beforeExecuteActionButton(clickParams) {
        if (typeof clickParams.context === "string") {
            clickParams.buttonContext = evaluateExpr(clickParams.context, this.model.root.evalContext);
        }
        return super.beforeExecuteActionButton(clickParams);
    }
}

registry.category("views").add("staff_seen_form", { ...formView, Controller: SeenFormController });
