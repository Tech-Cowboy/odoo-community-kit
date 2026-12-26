import { Component, proxy, signal, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { checkFileSize } from "@web/core/utils/files";
import { useService } from "@web/core/utils/hooks";
import { getDataURLFromFile } from "@web/core/utils/urls";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const LONGEST = 1600; // pixels: every line on a receipt can be read, and it is sent quickly from a parking lot as well

// The photo of a receipt, or a PDF. On a phone the button offers the camera, the photos and the files.
export class ReceiptField extends Component {
    static template = "staff_costs.Receipt";

    props = useProps(standardFieldProps);
    picker = signal.ref();

    setup() {
        this.notification = useService("notification");
        this.state = proxy({ busy: false, broken: false });
    }
    get value() {
        return this.props.record.data[this.props.name];
    }
    get isPdf() {
        return /\.pdf$/i.test(this.value.filename || "");
    }
    // Where it can be opened in full size, once it is saved.
    get link() {
        const { resModel, resId } = this.props.record;
        return resId && !this.value.content ? `/web/content/${resModel}/${resId}/${this.props.name}?unique=${this.value.checksum || ""}` : undefined;
    }
    get picture() {
        return this.link || `data:image/jpeg;base64,${this.value.content}`;
    }

    async onPicked(ev) {
        const file = ev.target.files[0];
        ev.target.value = ""; // so that the same photo can be chosen again
        if (!file || !checkFileSize(file.size, this.notification)) {
            return;
        }
        this.state.busy = true;
        try {
            const isPdf = file.type === "application/pdf";
            const content = (isPdf ? await getDataURLFromFile(file) : await smaller(file)).split(",")[1];
            this.state.broken = false;
            await this.props.record.update({ [this.props.name]: { filename: isPdf ? file.name : _t("receipt") + ".jpg", content } });
        } catch {
            this.notification.add(_t("This file can't be read here. Please take a photo, or choose a picture or a PDF."), { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }
    remove() {
        return this.props.record.update({ [this.props.name]: false });
    }
}

// Drawn again in a sensible size. That also leaves behind what a phone writes into a photo, like the place where it was taken.
async function smaller(file) {
    const photo = await createImageBitmap(file);
    const scale = Math.min(1, LONGEST / Math.max(photo.width, photo.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(photo.width * scale);
    canvas.height = Math.round(photo.height * scale);
    const pen = canvas.getContext("2d");
    pen.fillStyle = "white"; // see-through pictures would turn black
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.drawImage(photo, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85);
}

registry.category("fields").add("staff_receipt", {
    component: ReceiptField,
    displayName: _t("Receipt"),
    supportedTypes: ["binary"],
});
