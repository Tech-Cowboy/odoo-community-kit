import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { tidy } from "./tidy";

/**
 * The switch from My Preferences once more, in the menu under your own picture: for looking at a screen with and without,
 * two clicks are better than a form.
 */
registry.category("user_menuitems").add("web_tidy.switch", () => {
    const orm = useService("orm");
    return {
        type: "switch",
        id: "tidy_screens",
        description: _t("Tidy screens"),
        isChecked: tidy,
        // Odoo may call this twice for one click, on the line and on the switch in it. `tidy` stays the same until the page is
        // loaded again, so the second call changes nothing.
        async callback() {
            await orm.write("res.users", [user.userId], { tidy_screens: !tidy });
            browser.location.reload();
        },
        sequence: 51, // right after My Preferences
    };
});
