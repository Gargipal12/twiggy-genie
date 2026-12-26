"""Diet and allergen rules. Every path that adds or orders food goes through here."""
from dataclasses import dataclass

# What each user diet may eat, by dish class.
ALLOWED = {
    "veg": {"veg"},
    "jain": {"veg"},  # plus the jain_friendly check below
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
KNOWN_ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
# One word can mean several allergens. When in doubt, block more.
SYNONYMS = {"peanuts": ("peanut",), "groundnut": ("peanut",), "groundnuts": ("peanut",),
            "nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut"),
            "tree nut": ("tree_nut",), "tree nuts": ("tree_nut",), "tree_nuts": ("tree_nut",),
            "milk": ("dairy",), "lactose": ("dairy",), "wheat": ("gluten",), "eggs": ("egg",),
            "prawn": ("shellfish",), "prawns": ("shellfish",), "soya": ("soy",),
            # Hinglish
            "moongphali": ("peanut",), "mungfali": ("peanut",), "moongfali": ("peanut",),
            "doodh": ("dairy",), "anda": ("egg",), "ande": ("egg",), "jhinga": ("shellfish",),
            "kaju": ("tree_nut",), "badam": ("tree_nut",), "gehu": ("gluten",), "gehun": ("gluten",)}


@dataclass(frozen=True)
class Dish:
    id: str
    name: str
    price: int  # rupees
    diet_class: str  # "veg" | "egg" | "nonveg"
    jain_friendly: bool
    allergens: tuple[str, ...] | None  # None means unknown


def normalize(allergens: list[str]) -> set[str]:
    """Map user words to dataset allergen names. Unknown words raise, never pass silently."""
    result: set[str] = set()
    for word in allergens:
        key = word.strip().lower()
        names = SYNONYMS.get(key, (key,))
        if not set(names) <= KNOWN_ALLERGENS:
            raise ValueError(f"unknown allergen: {word}. Known: {sorted(KNOWN_ALLERGENS)}")
        result.update(names)
    return result


def violations(dish: Dish, diet: str, allergens: list[str]) -> list[str]:
    """Return why this dish is unsafe for this user. Empty list means allowed."""
    problems = []
    if dish.diet_class not in ALLOWED.get(diet, set()):
        problems.append(f"{dish.name} is not allowed on a {diet} diet")
    elif diet == "jain" and not dish.jain_friendly:
        problems.append(f"{dish.name} is not Jain-friendly")
    avoid = normalize(allergens)
    if avoid and dish.allergens is None:
        problems.append(f"{dish.name} has no allergen information")
    elif avoid:
        hit = avoid & {a.lower() for a in dish.allergens}
        if hit:
            problems.append(f"{dish.name} contains {', '.join(sorted(hit))}")
    return problems
