import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";

// What went wrong, in the words of the server. They are written for people.
export function wrong(error) {
    return error.data?.message || _t("There is no connection right now. Please try again.");
}

// "2 minutes ago". The first minute has no numbers, because they would be old before anybody read them.
export function ago(when) {
    const time = deserializeDateTime(when);
    return time.diffNow().as("seconds") > -60 ? _t("just now") : time.toRelative();
}
