import { whenReady } from "@odoo/owl";
import { session } from "@web/session";
import { user } from "@web/core/user";

/**
 * The switch. Every user has one in My Preferences, and the server sends it with the page.
 *
 * Off means Odoo's own screens, not "almost": every style of this module needs the class `o_tidy` on the page, and every
 * change to one of Odoo's components asks `tidy` first.
 */
export const tidy = Boolean(session.tidy_screens);

whenReady(() => document.body.classList.toggle("o_tidy", tidy));

/**
 * Our own words are English. Where Odoo speaks another language, its translated words stay: "Aucun" says less than "Nobody yet", but
 * everybody there understands it.
 */
export const english = Boolean(user.lang?.startsWith("en"));

/**
 * "Sales Team" in the middle of a sentence is "sales team", and "UTM Campaign" is "UTM campaign".
 * Only in English: German, for one, writes its nouns with a capital.
 */
export function inSentence(words) {
    return english ? words.replace(/\b[A-Z](?![A-Z])/g, (letter) => letter.toLowerCase()) : words;
}
