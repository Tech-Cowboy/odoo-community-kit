import { t } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { TitlePlugin } from "@web/core/browser/title_plugin";
import { dialogProps } from "@web/core/dialog/dialog";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { UserMenu } from "@web/webclient/user_menu/user_menu";

const brand = session.white_label;

if (brand) {
    // The menu of the user: "Help" leads to your support instead of to the maker of the program. Without an address there's no such entry.
    // "My Subscription", about what is bought from Odoo, isn't for everybody.
    const { support_url: address } = brand;
    patch(UserMenu.prototype, {
        getElements() {
            const items = super.getElements().filter(({ id }) => id !== "mysubscription_user_menu" && (address || id !== "support"));
            const help = items.find(({ id }) => id === "support");
            if (help) {
                // An email address in a new tab would leave an empty tab behind.
                Object.assign(help, { href: address, callback: () => browser.open(address, address.startsWith("http") ? "_blank" : "_self") });
            }
            return items;
        },
    });
    // Each browser tab: first what is open, then your name
    patch(TitlePlugin.prototype, {
        setParts(parts) {
            super.setParts(parts);
            const all = this.titleParts();
            delete all.brand;
            all.brand = brand.name;
        },
    });
    // Windows without a title of their own
    dialogProps.title = t.string().optional(brand.name);
}
