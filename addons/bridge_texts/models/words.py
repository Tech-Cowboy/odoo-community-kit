"""Letters and numbers, the way the phone company wants them."""
import re
import unicodedata

LONGEST = 300  # characters: two parts on the bill
# What has a plain twin, but not one that Unicode knows about
TWINS = str.maketrans({
    "’": "'", "‘": "'", "`": "'", "“": '"', "”": '"', "„": '"', "–": "-", "—": "-", "•": "-", "…": "...", "€": "EUR",
    "ß": "ss", "æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ı": "i",
    "[": "(", "]": ")", "{": "(", "}": ")", "~": "-", "^": "", "|": "/", "\\": "/",  # these count double in a text
})


def plain(words):
    """Only letters that every phone has. With a single other one, 70 characters fit in a text instead of 160."""
    words = unicodedata.normalize("NFKD", (words or "").translate(TWINS)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", words).strip()


def parts(words):
    """How many texts the phone company counts."""
    return 1 if len(words) <= 160 else -(-len(words) // 153)


def number(words):
    """(555) 555-0101 -> +15555550101. Numbers from outside the US and Canada need their plus sign. None: not a phone number."""
    digits = re.sub(r"\D", "", words or "")
    if (words or "").strip().startswith("+"):
        return f"+{digits}" if re.fullmatch(r"[1-9]\d{7,14}", digits) else None
    digits = digits[1:] if len(digits) == 11 and digits.startswith("1") else digits
    return f"+1{digits}" if re.fullmatch(r"[2-9]\d\d[2-9]\d{6}", digits) else None


def pretty(found):
    """+15555550101 -> (555) 555-0101"""
    return re.sub(r"^\+1(\d{3})(\d{3})(\d{4})$", r"(\1) \2-\3", found or "")
