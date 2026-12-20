"""What FashionCLIP is asked: the label sentences behind each contract category and style.

Each label is completed to ``PROMPT`` ("a photo of <label>"). A category gets several concrete labels
("jeans", "a skirt", ...) because the model knows garments by their everyday names far better than by
"a bottom". A category's confidence is the sum of its labels' probabilities, and its closest label
becomes the garment's tag (article dropped: "a saree" -> "saree").

Tuning: change a label, then run ``scripts/evaluate_garment_classifier.py --cutout`` on the photo set and compare
the table before and after (docs/evaluation/ has the latest runs). Tune on one set of photos and judge on another that
the tuning never saw, or the numbers only say how well the labels were fitted. Keys must stay the contract's enum
values; a test enforces it.
"""

PROMPT = "a photo of {}"

CATEGORY_LABELS: dict[str, tuple[str, ...]] = {
    "TOP": (
        "a t-shirt", "a graphic t-shirt", "a shirt", "a button-up shirt", "a blouse", "a sweater", "a hoodie",
        "a sweatshirt", "a tank top", "a polo shirt", "a crop top", "a kurta", "a tunic", "a long-sleeve top",
        "a knit top", "a turtleneck",
    ),
    "BOTTOM": (
        "jeans", "trousers", "pants", "chinos", "shorts", "a skirt", "a pleated skirt", "a mini skirt",
        "a sarong", "breeches", "culottes", "cargo pants",
    ),
    # A long dress is easily taken for a kurta (a long tunic): the extra dress shapes counter that.
    "DRESS": (
        "a dress", "a maxi dress", "a long dress", "a wrap dress", "a shirt dress", "a jumpsuit", "a saree",
        "a gown", "a sundress", "an evening gown", "a wedding dress", "a cocktail dress", "a ball gown",
    ),
    # Long and fur coats are taken for dresses unless the coat shapes are named.
    "OUTERWEAR": (
        "a jacket", "a coat", "a long coat", "an overcoat", "a trench coat", "a raincoat", "a parka",
        "a puffer jacket", "a fur coat", "a blazer", "a cardigan", "a denim jacket", "a leather jacket",
        "a bomber jacket", "a windbreaker", "a cape", "a cloak", "a tailcoat", "a hooded jacket",
        "a suit jacket",
    ),
    "FOOTWEAR": (
        "sneakers", "shoes", "high heels", "sandals", "boots", "slippers", "leather boots", "ankle boots",
        "cowboy boots", "loafers", "flip-flops", "an oxford shoe", "running shoes", "clogs", "a pair of shoes",
        "moccasins", "pumps",
    ),
    "ACCESSORY": (
        "a handbag", "a purse", "a backpack", "a belt", "a hat", "a cap", "a wristwatch", "a watch", "a scarf",
        "sunglasses", "a necktie", "gloves", "a wallet", "a necklace", "a bracelet", "a bow tie",
    ),
    # Underclothes need their own everyday names (corset, petticoat, bloomers, long johns): with only "underwear"
    # and "a bra" the model files a petticoat under skirts and a corset under blouses, and says so with 100%.
    "INNERWEAR": (
        "underwear", "a bra", "a brassiere", "a bralette", "a corset", "boxer shorts", "briefs", "panties",
        "socks", "stockings", "a camisole", "a petticoat", "an underskirt", "a slip", "bloomers", "long johns",
        "an undershirt", "a chemise", "a bustier",
    ),
    # Swimwear is here too: without a swimsuit label a bathing suit is taken for a dress.
    "ACTIVEWEAR": (
        "a sports bra", "gym leggings", "track pants", "a sports jersey", "a football jersey",
        "a basketball jersey", "cycling shorts", "running shorts", "a swimsuit", "a one-piece swimsuit",
        "a bikini", "swim trunks", "a bathing suit", "a leotard", "a wetsuit", "a tracksuit", "yoga pants",
        "a compression shirt", "a gym tank top",
    ),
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

# The model's own probabilities are far too sure of themselves: in the first evaluation every wrong answer came back at
# 0.97 to 1.00, and the platform trusts a category from 0.6. The label scores are divided by this before the softmax,
# which flattens them, so only a clear lead reaches 0.6 and a close call goes to the user to confirm. 3.0 is where, on
# the three photo sets checked (docs/evaluation/), no wrong answer was left at 0.6 or more; the price is that about half
# of the garments are sent to the user to confirm. A smaller value trusts more and is wrong more often.
CATEGORY_TEMPERATURE = 3.0

# Style is optional in the contract. Below this probability no style is clearly ahead, so none is sent
# rather than a guess the outfit scorer would then trust.
STYLE_MIN_PROBABILITY = 0.4


def tag_for(label: str) -> str:
    """The tag a label becomes: lower case, without a leading article."""
    for article in ("a ", "an "):
        if label.startswith(article):
            return label[len(article):]
    return label
