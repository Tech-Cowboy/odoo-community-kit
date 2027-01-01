// Longest side of a photo in pixels: enough to read what is on a bag, small enough to send with one bar of signal.
const LONGEST = 1600;

const read = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
});

// Makes a photo smaller before it is sent, and turns it the right way up: phones often save it lying down, with a note to turn it.
// A picture this browser can't open is sent as it is, and the server has a look at it.
export async function smallPhoto(file) {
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
        return canvas.toDataURL("image/jpeg", 0.85);
    } catch {
        return read(file);
    }
}
