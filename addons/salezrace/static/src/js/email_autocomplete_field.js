/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

import { Component } from "@odoo/owl";

/**
 * Char email field with catalog autocomplete (prefix matches preferred via
 * salezrace.email name_search). Avoids Many2one in editable lists, which
 * can leave editedRecord undefined when Save is clicked.
 */
export class SalezRaceEmailAutocompleteField extends Component {
    static template = "salezrace.EmailAutocompleteField";
    static components = { AutoComplete };
    static props = {
        ...standardFieldProps,
        placeholder: { type: String, optional: true },
    };

    setup() {
        this.orm = useService("orm");
    }

    get value() {
        return this.props.record.data[this.props.name] || "";
    }

    get sources() {
        return [
            {
                options: async (request) => {
                    const term = (request || "").trim();
                    if (!term) {
                        return [];
                    }
                    const matches = await this.orm.call("salezrace.email", "name_search", [], {
                        name: term,
                        operator: "ilike",
                        limit: 12,
                    });
                    return matches.map(([id, label]) => ({
                        value: label,
                        label,
                        id,
                    }));
                },
            },
        ];
    }

    async onSelect(option) {
        const email = option?.value || option?.label || "";
        await this.props.record.update({ [this.props.name]: email });
    }

    async onChange({ inputValue }) {
        const email = (inputValue || "").trim();
        await this.props.record.update({ [this.props.name]: email || false });
    }
}

export const salezraceEmailAutocompleteField = {
    component: SalezRaceEmailAutocompleteField,
    displayName: _t("Email Autocomplete"),
    supportedTypes: ["char"],
    extractProps: ({ attrs }) => ({
        placeholder: attrs.placeholder,
    }),
};

registry.category("fields").add("salezrace_email_autocomplete", salezraceEmailAutocompleteField);
