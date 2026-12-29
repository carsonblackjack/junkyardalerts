"""How to write a car's name. The yards list "SUBARU OUTBACK"; people read
"Subaru Outback". And which row to walk to first. The pages and the emails
both use these."""
import re
from html import escape

# Makes that are acronyms and should stay uppercase in prose.
_ACRONYM_MAKES = {"BMW", "GMC", "AMC", "MG", "FIAT"}
# Models that don't follow the rule in display_model.
_MODEL_NAMES = {
    "4RUNNER": "4Runner", "LESABRE": "LeSabre", "DEVILLE": "DeVille", "TRAILBLAZER": "TrailBlazer",
    "S-TYPE": "S-Type", "X-TYPE": "X-Type", "E-CLASS": "E-Class", "C-CLASS": "C-Class", "S-CLASS": "S-Class",
    "I30": "i30", "I35": "i35", "XA": "xA", "XB": "xB", "XD": "xD", "TC": "tC", "IM": "iM", "IQ": "iQ",
}
# Short words that really are words, not initials.
_SHORT_WORDS = {
    "AM", "AIR", "BIG", "CAB", "CAR", "DEL", "EOS", "EXT", "FE", "FIT", "FOX", "ION", "KA", "MAX", "NEW", "RAM", "RED",
    "RIO", "SKY", "SOL", "VAN", "VUE",
}


def display_make(make):
    make = make.strip()
    return make.upper() if make.upper() in _ACRONYM_MAKES else make.title()


def display_model(model):
    """Models like "CR-V" or "F-150" or "SILVERADO 1500" look wrong when
    naively title-cased, so only title-case real words: letters only, and
    longer than three characters unless they're in the list above."""
    words = []
    for word in model.strip().split():
        upper = word.upper()
        if upper in _MODEL_NAMES:
            words.append(_MODEL_NAMES[upper])
        elif re.fullmatch(r"\d{3}[IDX]+", upper):  # BMW's 325i, 335d, 328xi
            words.append(upper.lower())
        elif word.isalpha() and (len(word) > 3 or upper in _SHORT_WORDS):
            words.append(word.title())
        else:
            words.append(upper)
    return " ".join(words)


def car_name(make, model=""):
    """"Subaru Outback", or just "Subaru" with no model."""
    return f"{display_make(make)} {display_model(model)}".strip()


def unsplit(text):
    """The text as HTML, with names like F-150 kept on one line."""
    return re.sub(r"\w+(-\w+)+", r'<span style="white-space:nowrap">\g<0></span>', escape(text))


def row_order(row):
    """For sorting: row 2, row 12, row 12B, then the cars with no row."""
    number = re.match(r"\d+", row or "")
    return int(number[0]) if number else float("inf"), row or ""


def pluralize(noun):
    if noun == "person":
        return "people"
    if noun.endswith(("s", "x", "z", "ch", "sh")):
        return noun + "es"
    if noun.endswith("y") and noun[-2:-1] not in "aeiou":
        # Names keep their y ("Legacys", "Galaxys"); ordinary words don't.
        return noun + "s" if noun[:1].isupper() else noun[:-1] + "ies"
    return noun + "s"


def vehicle_noun(make, model, count):
    """"Honda Civics" / "Honda Civic" / "Honda vehicles"."""
    make_text = display_make(make)
    if model:
        name = f"{make_text} {display_model(model)}"
        return name if count == 1 else pluralize(name)
    return f"{make_text} vehicle" if count == 1 else f"{make_text} vehicles"


def count_of(number, noun):
    """"1 match", "1,204 matches"."""
    return f"{number:,} {noun if number == 1 else pluralize(noun)}"
