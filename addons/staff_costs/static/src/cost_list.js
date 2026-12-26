import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

// The buttons above the list say which version of each expense was on the page. See _in_state in models/cost.py.
export class CostListController extends ListController {
    async beforeExecuteActionButton(clickParams) {
        const lines = this.model.root.selection.map((line) => [line.resId, line.data.times_sent]);
        clickParams.buttonContext = { ...clickParams.buttonContext, seen_times_sent: Object.fromEntries(lines) };
        return super.beforeExecuteActionButton(clickParams);
    }
}

registry.category("views").add("staff_cost_list", { ...listView, Controller: CostListController });
