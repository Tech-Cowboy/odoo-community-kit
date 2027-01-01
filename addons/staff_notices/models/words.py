"""The words of a text message, and what they cost.

160 letters fit into one text as long as all of them are in the alphabet of the phone companies. With a single other one, only 70 do. So a
curly quote can double the price, and here it becomes a straight one."""
import re
import unicodedata

PLAIN = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
TWINS = str.maketrans({"’": "'", "‘": "'", "`": "'", "“": '"', "”": '"', "„": '"', "–": "-", "—": "-", "•": "-", "…": "...", "€": "EUR ",
                       "[": "(", "]": ")", "{": "(", "}": ")", "~": "-", "|": "/", "\\": "/"})


def plain(words):
    """The same words in letters that cost less: a straight quote for a curly one, a for á. Little pictures are left out. ñ is in the
    alphabet and stays, and so does everything written in another alphabet."""
    kept = []
    for letter in unicodedata.normalize("NFC", (words or "").translate(TWINS)):
        twin = letter if letter in PLAIN else unicodedata.normalize("NFKD", letter)[:1]
        if twin in PLAIN:
            kept.append(twin)
        elif unicodedata.category(letter) not in ("So", "Sk", "Cf") and letter != "\ufe0f":
            kept.append(letter)
    return " ".join("".join(kept).split())


def count(words):
    """How many texts the phone company counts for this."""
    one, each = (160, 153) if set(words) <= PLAIN else (70, 67)
    size = len(words.encode("utf-16-le")) // 2
    return 1 if size <= one else -(-size // each)


def pieces(text):
    """The text in pieces, so that an address in it can be clicked. The page writes every piece as text, so nothing in it is ever code."""
    found = []
    for piece in re.split(r"(https?://[^\s<>\"']+[^\s<>\"'.,;:!?)])", text or ""):
        if piece:
            found.append({"text": piece, "url": piece if piece.startswith(("http://", "https://")) else False})
    return found
