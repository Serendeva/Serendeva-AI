"""What FashionCLIP is asked: the label sentences behind each contract category and style.

Each label is completed to ``PROMPT`` ("a photo of <label>"). A category gets several concrete labels
("jeans", "a skirt", ...) because the model knows garments by their everyday names far better than by
"a bottom". A category's confidence is the sum of its labels' probabilities, and its closest label
becomes the garment's tag (article dropped: "a saree" -> "saree").

Tuning: change a label, then run ``scripts/evaluate_garment_classifier.py`` on the photo set and compare
the table before and after (see PROGRESS.md for the latest run). Keys must stay the contract's enum
values; a test enforces it.
"""

PROMPT = "a photo of {}"

CATEGORY_LABELS: dict[str, tuple[str, ...]] = {
    "TOP": (
        "a t-shirt", "a shirt", "a blouse", "a sweater", "a hoodie", "a tank top", "a polo shirt",
        "a crop top", "a kurta",
    ),
    "BOTTOM": ("jeans", "trousers", "shorts", "a skirt", "a sarong"),
    # A long dress is easily taken for a kurta (a long tunic): the extra dress shapes counter that.
    "DRESS": (
        "a dress", "a maxi dress", "a long dress", "a wrap dress", "a shirt dress", "a jumpsuit",
        "a saree", "a gown",
    ),
    "OUTERWEAR": ("a jacket", "a coat", "a blazer", "a cardigan", "a denim jacket"),
    "FOOTWEAR": ("sneakers", "shoes", "high heels", "sandals", "boots", "slippers"),
    "ACCESSORY": ("a handbag", "a backpack", "a belt", "a hat", "a cap", "a watch", "a scarf", "sunglasses"),
    "INNERWEAR": ("underwear", "a bra", "boxer shorts", "socks"),
    "ACTIVEWEAR": ("a sports bra", "gym leggings", "track pants", "a sports jersey"),
}

STYLE_LABELS: dict[str, str] = {
    "CASUAL": "casual clothing",
    "FORMAL": "formal clothing",
    "SMART_CASUAL": "smart casual clothing",
    "SPORTY": "sportswear",
    "TRADITIONAL": "traditional clothing",
    "STREETWEAR": "streetwear",
    "BOHEMIAN": "bohemian clothing",
    "VINTAGE": "vintage clothing",
}

# Style is optional in the contract. Below this probability no style is clearly ahead, so none is sent
# rather than a guess the outfit scorer would then trust.
STYLE_MIN_PROBABILITY = 0.4


def tag_for(label: str) -> str:
    """The tag a label becomes: lower case, without a leading article."""
    for article in ("a ", "an "):
        if label.startswith(article):
            return label[len(article):]
    return label
