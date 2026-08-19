/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

export class DashboardClientAction extends Component {
    static template = "salezrace.DashboardClientAction";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            loading: true,
            categoryPairs: [],
        });

        onWillStart(() => this.fetchDashboardData());
    }

    print() {
        this.action.doAction('salezrace.action_report_salezrace_dashboard');
    }

    async fetchDashboardData() {
        this.state.loading = true;
        const pairs = await this.orm.call(
            "salezrace.racer",
            "get_dashboard_data",
            []
        );

        // Keep original UX: hide category cards where both sides are empty placeholders.
        this.state.categoryPairs = pairs.filter(pair => {
            const maleRacers = pair?.male?.racers || [];
            const femaleRacers = pair?.female?.racers || [];
            const hasMaleRacers = maleRacers.some(racer => Object.keys(racer).length > 0);
            const hasFemaleRacers = femaleRacers.some(racer => Object.keys(racer).length > 0);
            return hasMaleRacers || hasFemaleRacers;
        });

        this.state.loading = false;
    }


}

registry.category("actions").add("salezrace.dashboard_action", DashboardClientAction);
