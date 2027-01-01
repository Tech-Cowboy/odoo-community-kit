// Makes the photo smaller before it is sent, and shows it. Without this script the form works all the same, it only takes longer to send.
const LONGEST = 1600;
const field = document.getElementById("photo");

field?.addEventListener("change", async () => {
    const [file] = field.files;
    const label = field.closest("label");
    label.querySelector("img")?.remove();
    label.classList.toggle("there", Boolean(file));
    label.querySelector("span").textContent = file ? "Another photo" : "Add a photo";
    if (!file) {
        return;
    }
    try {
        const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
        const scale = Math.min(1, LONGEST / Math.max(picture.width, picture.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(picture.width * scale);
        canvas.height = Math.round(picture.height * scale);
        const paper = canvas.getContext("2d");
        paper.fillStyle = "white";
        paper.fillRect(0, 0, canvas.width, canvas.height);
        paper.drawImage(picture, 0, 0, canvas.width, canvas.height);
        const small = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
        const chosen = new DataTransfer();
        chosen.items.add(new File([small], "photo.jpg", { type: "image/jpeg" }));
        field.files = chosen.files;
        const shown = new Image();
        shown.src = canvas.toDataURL("image/jpeg", 0.6);
        shown.alt = "Your photo";
        label.prepend(shown);
    } catch {
        // This browser can't open it. It is sent as it is, and the server has a look.
        label.querySelector("span").textContent = file.name;
    }
});

// One press is enough, also when the connection is slow.
document.querySelector("form")?.addEventListener("submit", (ev) => {
    const button = ev.target.querySelector("button");
    button.textContent = "Sending ...";
    setTimeout(() => { button.disabled = true; });
});
window.addEventListener("pageshow", () => {
    const button = document.querySelector("form button");
    if (button?.disabled) {
        Object.assign(button, { disabled: false, textContent: "Send" }); // came back with the browser's own button
    }
});
