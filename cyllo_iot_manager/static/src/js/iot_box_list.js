/** @odoo-module **/
import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ListController } from "@web/views/list/list_controller";
import { useService } from "@web/core/utils/hooks";
export class IotBoxListController extends ListController {
    setup() {
        super.setup(...arguments);
        this.iotAction = useService("action");
        this.iotOrm    = useService("orm");
    }

    async iotScanForBoxes() {
        const result = await this.iotOrm.call(
            "iot.box.scan.wizard",
            "action_open",
            [],
            {}
        );
        await this.iotAction.doAction(result);
    }
}

registry.category("views").add("iot_box_list", {
    ...listView,
    Controller:     IotBoxListController,
        buttonTemplate: "cyllo_iot_manager.IotBoxListButtons",
});
