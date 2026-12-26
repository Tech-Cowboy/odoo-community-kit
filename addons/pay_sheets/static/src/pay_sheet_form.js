import { registry } from "@web/core/registry";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

// "Approve" says which numbers were on the screen. If they are others by now, because somebody else changed something or because the days were
// changed right before, the server shows them first. This is taken before the form is saved, because saving brings the new ones along.
export class PaySheetController extends FormController {
    async beforeExecuteActionButton(clickParams) {
        if (clickParams.name === "action_approve") {
            clickParams.buttonContext = { pay_sheet_shown: this.model.root.data.shown };
        }
        return super.beforeExecuteActionButton(clickParams);
    }
}

registry.category("views").add("pay_sheet_form", { ...formView, Controller: PaySheetController });
