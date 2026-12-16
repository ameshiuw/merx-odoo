/* global Sha1 */

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

/**
 * Line discounts above the till's limit need a manager (story S1904).
 *
 * Cashiers type the discount as one number (Odoo's own "restricted discount" popup) instead of digit
 * by digit, so the approval is asked once, for the final value. The approving manager is stored on
 * the order line and sent to Odoo with the order, where it is listed under Discount Approvals.
 */
patch(PosStore.prototype, {
    merxDiscountLimit() {
        return this.config.module_pos_hr ? this.config.merx_discount_limit || 0 : 0;
    },

    restrictLineDiscountChange() {
        const limit = this.merxDiscountLimit();
        return super.restrictLineDiscountChange(...arguments) || (limit > 0 && this.getCashier()?._role !== "manager");
    },

    async setDiscountFromUI(line, val) {
        const limit = this.merxDiscountLimit();
        const discount = Math.min(Math.max(parseFloat(val) || 0, 0), 100);
        if (!limit || discount <= limit) {
            line.merx_discount_approver_id = undefined;
            return super.setDiscountFromUI(line, val);
        }
        const cashier = this.getCashier();
        let approver;
        if (cashier?._role === "manager") {
            approver = cashier;
        } else if (line.merx_discount_approver_id && discount <= (line.merxApprovedDiscount || 0)) {
            approver = line.merx_discount_approver_id;
        } else {
            approver = await this.merxAskManagerApproval(discount, limit);
            if (!approver) {
                return;
            }
        }
        line.merx_discount_approver_id = approver;
        line.merxApprovedDiscount = discount;
        return super.setDiscountFromUI(line, val);
    },

    /** A manager chooses their name and types their PIN; returns the employee, or undefined. */
    async merxAskManagerApproval(discount, limit) {
        const managers = this.models["hr.employee"].filter((e) => e._role === "manager" && e._pin);
        if (!managers.length) {
            this.notification.add(
                _t("No manager with a PIN can approve it. Ask an administrator to set manager PINs."),
                { type: "danger", title: `${_t("Discount not applied")} (> ${limit}%)` }
            );
            return;
        }
        const manager = await makeAwaitable(this.dialog, SelectionPopup, {
            title: `${discount}%: ${_t("manager approval needed")} (${_t("limit")} ${limit}%)`,
            list: managers.map((m) => ({ id: m.id, label: m.name, isSelected: false, item: m })),
        });
        if (!manager) {
            return;
        }
        const pin = await makeAwaitable(this.dialog, NumberPopup, {
            title: `${manager.name}: ${_t("enter your PIN")}`,
            formatDisplayedValue: (x) => x.replace(/./g, "•"),
        });
        if (!pin || Sha1.hash(pin) !== manager._pin) {
            this.notification.add(_t("The discount was not applied."), {
                type: "warning",
                title: _t("Wrong PIN"),
            });
            return;
        }
        return manager;
    },
});
