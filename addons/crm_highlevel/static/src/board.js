import { onWillDestroy } from "@odoo/owl";
import { crmKanbanView } from "@crm/views/crm_kanban/crm_kanban_view";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";

// Leads that come from GoHighLevel show up on an open pipeline by themselves. Not while somebody drags, types or has chosen something.
patch(crmKanbanView.Controller.prototype, {
    setup() {
        super.setup();
        const again = useDebounced(() => {
            const page = this.rootRef();
            const busy = this.quickCreateState.isOpen || this.model.root.selection?.length || document.querySelector(".o_dragged, .modal, .o_popover");
            if (page && !busy && !this.model.useSampleModel) {
                this.model.load();
            }
        }, 400);
        onWillDestroy(useService("bus_service").subscribe("highlevel.leads", again));
    },
});
