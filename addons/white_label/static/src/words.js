/**
 * The word "Odoo" in the texts of the browser code becomes your name. The rule is the one of models/words.py, and comes from there.
 * Only texts that the program looks up go through here, before names and numbers are filled in. What people wrote never does.
 */
import { LocalizationPlugin } from "@web/core/l10n/localization_plugin";
import { translatedTermsGlobal } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";

const brand = session.white_label;

export function rename(text, { word, name, assistant } = brand || {}) {
    if (!word || !text.includes("Odoo") || text.trim() === "Odoo") {
        return text;
    }
    return text.replace(new RegExp(word, "g"), (found, bot) => (bot ? assistant : name));
}

if (brand) {
    // Other languages: the texts arrive as a list.
    patch(LocalizationPlugin.prototype, {
        updateTranslations(result) {
            const modules = {};
            for (const [module, { messages }] of Object.entries(result.modules)) {
                modules[module] = { messages: messages.map(({ id, string }) => ({ id, string: rename(string) })) };
            }
            return super.updateTranslations({ ...result, modules });
        },
    });
    // English has no list, and no list is complete: a text that isn't found falls through to here.
    const missing = new Proxy({}, { get: (_, text) => (typeof text === "string" && text.includes("Odoo") ? rename(text) : undefined) });
    Object.setPrototypeOf(translatedTermsGlobal, missing);
}
