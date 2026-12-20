"""Built-in plain-language guide to common ingredients and additives.

This works offline and instantly. It is checked first; only terms it does not know
are looked up online by the web scraper (see `scraper/wikipedia_scraper.py`).

Each note is written in short, simple sentences so it is easy to read and to hear.
E-numbers are the European additive codes; the same numbers are used worldwide as
INS numbers (for example "Emulsifier (322)" on many Asian labels).
"""
import re
from dataclasses import dataclass
from typing import Optional

SOURCE_NAME = "Built-in guide"
CHILDREN_COLOUR_WARNING = (
    " In Europe, foods with this colour must carry the warning: may have an adverse "
    "effect on activity and attention in children."
)
POLYOL_NOTE = " Eating a lot of it can have a laxative effect (loose stools)."


@dataclass(frozen=True)
class IngredientNote:
    names: tuple[str, ...]
    explanation: str
    codes: tuple[str, ...] = ()
    loose: bool = True  # False: only match when the whole term equals one of the names

    @property
    def title(self) -> str:
        code_part = f" ({self.codes[0].upper()})" if self.codes else ""
        return f"{self.names[0].capitalize()}{code_part}"


def note(names: str, explanation: str, codes: str = "", loose: bool = True) -> IngredientNote:
    """Short way to write a note: names and codes are '|'-separated strings."""
    return IngredientNote(
        tuple(name.strip() for name in names.split("|")),
        explanation,
        tuple(code.strip() for code in codes.split("|") if code.strip()),
        loose,
    )


INGREDIENT_NOTES = (
    # ---------- sugars and sweeteners ----------
    note("sugar|sugars|sucrose|cane sugar|brown sugar|icing sugar|raw sugar|beet sugar",
         "Ordinary sugar. It adds sweetness and energy but no other nutrients. "
         "Eating a lot of added sugar is linked to tooth decay and weight gain."),
    note("dextrose|glucose|fructose",
         "Simple sugars used to sweeten food. They count as added sugar."),
    note("glucose syrup|corn syrup|glucose-fructose syrup|high fructose corn syrup|"
         "fructose-glucose syrup|dried glucose syrup|rice syrup",
         "A sweet syrup made from starch, often from corn or wheat. It sweetens food and keeps "
         "it soft. It counts as added sugar."),
    note("invert sugar|invert sugar syrup|golden syrup",
         "Sugar syrup that has been split into glucose and fructose. It keeps baked food moist. "
         "It counts as added sugar."),
    note("honey", "A natural sweet syrup made by bees. It counts as added sugar. "
         "Honey should not be given to babies under one year old."),
    note("molasses|treacle|jaggery",
         "Dark, strong-tasting sugar syrup or block sugar. It counts as added sugar."),
    note("maltodextrin",
         "A powder made from starch. It adds bulk and mild sweetness and is digested quickly."),
    note("fruit juice concentrate|apple juice concentrate|grape juice concentrate",
         "Fruit juice with most of the water removed. It is used to sweeten food and counts as "
         "free sugar."),
    note("aspartame", "A zero-calorie sweetener. It contains a source of phenylalanine, so people "
         "with the condition phenylketonuria (PKU) must avoid it.", "e951"),
    note("acesulfame k|acesulfame potassium|acesulfame",
         "A zero-calorie sweetener, about 200 times sweeter than sugar.", "e950"),
    note("sucralose", "A zero-calorie sweetener made from sugar. It is much sweeter than sugar.", "e955"),
    note("saccharin|sodium saccharin", "One of the oldest zero-calorie sweeteners.", "e954"),
    note("cyclamate|sodium cyclamate", "A zero-calorie sweetener often mixed with saccharin.", "e952"),
    note("steviol glycosides|stevia|stevia extract",
         "A zero-calorie sweetener taken from the leaves of the stevia plant.", "e960"),
    note("sorbitol", "A sugar alcohol used as a low-calorie sweetener and to keep food moist."
         + POLYOL_NOTE, "e420"),
    note("mannitol", "A sugar alcohol used as a sweetener and dusting powder." + POLYOL_NOTE, "e421"),
    note("maltitol|maltitol syrup", "A sugar alcohol used in 'sugar-free' sweets and chocolate."
         + POLYOL_NOTE, "e965"),
    note("xylitol", "A sugar alcohol sweetener often used in chewing gum. It is poisonous to dogs."
         + POLYOL_NOTE, "e967"),
    note("erythritol", "A sugar alcohol sweetener with almost no calories.", "e968"),
    note("isomalt", "A sugar replacer made from sugar, used in hard sweets." + POLYOL_NOTE, "e953"),
    note("glycerol|glycerine|glycerin",
         "A sweet, syrupy liquid that keeps food moist and soft.", "e422"),

    # ---------- salt ----------
    note("salt|sea salt|iodised salt|iodized salt|rock salt|sodium chloride|table salt",
         "Table salt. It adds flavour and helps preserve food. Too much salt can raise blood pressure."),

    # ---------- fats and oils ----------
    note("palm oil|palm fat|palm kernel oil|palmolein|palm olein",
         "A vegetable fat from the fruit of the oil palm. It is solid at room temperature, so it "
         "gives snacks and spreads a smooth texture. It is high in saturated fat."),
    note("coconut oil|coconut fat", "A plant fat from coconuts. It is high in saturated fat."),
    note("sunflower oil|vegetable oil|rapeseed oil|canola oil|soybean oil|soya oil|corn oil|"
         "maize oil|cottonseed oil|rice bran oil|groundnut oil|peanut oil|safflower oil",
         "A liquid cooking oil pressed from seeds, beans or nuts. It is used for frying and baking."),
    note("olive oil|extra virgin olive oil", "Oil pressed from olives. It is mostly unsaturated fat."),
    note("hydrogenated vegetable oil|hydrogenated fat|partially hydrogenated vegetable oil|"
         "hydrogenated palm oil|vanaspati|shortening|vegetable shortening",
         "Vegetable oil that has been hardened. Partly hardened (partially hydrogenated) fat can "
         "contain trans fats, which are bad for the heart."),
    note("margarine|vegetable fat spread", "A spread made from vegetable oils, used instead of butter."),
    note("vegetable fat|vegetable fats", "Fat made from plant oils, often palm or coconut."),

    # ---------- milk and dairy (milk allergen) ----------
    note("milk|whole milk|skimmed milk|skim milk|milk powder|skim milk powder|skimmed milk powder|"
         "whole milk powder|milk solids|milk protein|dried milk|condensed milk|milk fat",
         "A dairy ingredient. Milk is a common allergen, so it is not safe for people with a milk allergy."),
    note("whey|whey powder|whey protein|whey protein concentrate|demineralised whey",
         "The liquid left over from making cheese, usually dried into a powder. It comes from "
         "milk, so it is a milk allergen."),
    note("casein|sodium caseinate|calcium caseinate|caseinate",
         "The main protein in milk. It is a milk allergen, even in foods called 'non-dairy'."),
    note("lactose", "The natural sugar in milk. It comes from milk. People with lactose "
         "intolerance may get stomach upset from it."),
    note("butter|butter oil|ghee|anhydrous milk fat",
         "Dairy fat made from milk or cream. It is a milk allergen.", loose=False),
    note("cream|fresh cream|double cream|single cream",
         "The fatty part of milk. It is a milk allergen.", loose=False),
    note("cheese|cheese powder|cheddar|mozzarella|parmesan",
         "Made from milk. It is a milk allergen."),
    note("yogurt|yoghurt|yogurt powder|yoghurt powder|dahi",
         "Milk thickened by friendly bacteria. It is a milk allergen."),
    note("live cultures|live active cultures|yogurt cultures|yoghurt cultures|bacterial cultures|"
         "lactic cultures|probiotic cultures|starter culture",
         "Friendly bacteria that turn milk into yogurt or help ferment food."),

    # ---------- eggs, nuts, seeds, soy (allergens) ----------
    note("egg|eggs|whole egg|egg powder|dried egg|egg white|egg yolk|albumen|pasteurised egg",
         "Egg or part of an egg. Egg is a common allergen."),
    note("peanut|peanuts|groundnut|groundnuts|roasted peanuts",
         "Peanuts are legumes, not true nuts. Peanut is a serious allergen for some people."),
    note("almond|almonds|hazelnut|hazelnuts|cashew|cashews|walnut|walnuts|pistachio|pistachios|"
         "pecan|pecans|macadamia|brazil nut|tree nuts",
         "A tree nut. Tree nuts are a common allergen."),
    note("sesame|sesame seeds|sesame oil|tahini",
         "Sesame seeds or their oil or paste. Sesame is a common allergen."),
    note("soy|soya|soybeans|soya beans|soy protein|soya protein|soy flour|soya flour|"
         "hydrolysed soy protein|textured soy protein",
         "Made from soybeans. Soy is a common allergen."),
    note("soy sauce|soya sauce",
         "A salty sauce made from fermented soybeans and usually wheat. It contains soy and "
         "often gluten."),
    note("mustard|mustard seeds|mustard flour", "Mustard is a common allergen in Europe."),
    note("celery|celeriac|celery salt", "Celery is a common allergen in Europe."),

    # ---------- cereals and starches ----------
    note("wheat flour|flour|wheat|wheat starch|wheat semolina|semolina|maida|atta|"
         "whole wheat flour|wholemeal flour|whole grain wheat|durum wheat",
         "Ground wheat. It contains gluten, so it is not suitable for people with coeliac disease "
         "or a wheat allergy."),
    note("enriched flour|fortified wheat flour|enriched wheat flour",
         "White wheat flour with some vitamins and iron added back. It contains gluten."),
    note("wheat gluten|vital wheat gluten|gluten",
         "The main protein in wheat. It makes dough stretchy. Not suitable for people with "
         "coeliac disease."),
    note("barley|barley malt|barley malt extract|malt extract|malted barley|malt|malt flour",
         "Made from barley grain. It adds a sweet, toasted flavour. It contains gluten."),
    note("rye|rye flour", "A cereal grain. It contains gluten."),
    note("oats|oat flakes|rolled oats|oat flour|oatmeal",
         "Whole grain oats. They are high in fibre. Oats are often contaminated with wheat, so "
         "only oats labelled gluten-free are safe for people with coeliac disease."),
    note("rice|rice flour|broken rice|rice starch", "Rice or ground rice. It is naturally gluten-free."),
    note("corn|maize|cornmeal|maize flour|corn flour|cornflour|corn starch|cornstarch|maize starch|"
         "corn grits", "Corn (maize) or flour or starch made from it. It is naturally gluten-free. "
         "Corn starch is used to thicken food."),
    note("potato|potatoes|dehydrated potato|potato flakes|potato starch|potato powder",
         "Potato, or dried potato powder or starch."),
    note("modified starch|modified maize starch|modified corn starch|modified potato starch|"
         "modified tapioca starch|starch|tapioca starch|tapioca",
         "Starch, sometimes treated so it thickens or stabilises food better. "
         "Modified starch is not genetically modified; it is just processed.",
         "e1404|e1410|e1412|e1414|e1420|e1422|e1440|e1442|e1450"),
    note("dietary fibre|inulin|chicory root fibre|chicory fibre|oligofructose|polydextrose",
         "A fibre added to food. It is good for digestion, but a lot of it can cause wind."),

    # ---------- raising agents ----------
    note("sodium bicarbonate|bicarbonate of soda|baking soda|sodium hydrogen carbonate|sodium carbonates",
         "Baking soda. It gives off gas that makes cakes and biscuits rise.", "e500"),
    note("ammonium bicarbonate|ammonium carbonates|ammonium hydrogen carbonate",
         "A raising agent used in thin biscuits. The gas escapes during baking.", "e503"),
    note("potassium carbonates|potassium carbonate", "A raising agent and acidity regulator.", "e501"),
    note("baking powder|raising agent|raising agents|leavening",
         "A mix that makes baked goods rise while they cook."),
    note("diphosphates|disodium diphosphate|sodium acid pyrophosphate|triphosphates|polyphosphates",
         "Phosphate salts. In baking they make dough rise; in meat they help keep water in.",
         "e450|e451|e452"),
    note("yeast|baker's yeast|dried yeast", "A tiny fungus that makes bread and dough rise."),

    # ---------- acids and acidity regulators ----------
    note("citric acid", "A natural acid found in citrus fruit. It adds a sour taste and helps keep "
         "food fresh.", "e330"),
    note("sodium citrate|sodium citrates|trisodium citrate",
         "A salt of citric acid. It controls sourness and helps cheese melt smoothly.", "e331"),
    note("potassium citrate|potassium citrates", "A salt of citric acid that controls sourness.", "e332"),
    note("lactic acid", "A mild acid made by fermentation. It adds a tangy taste and acts as a "
         "preservative. Despite the name it is usually not made from milk.", "e270"),
    note("acetic acid|vinegar|spirit vinegar|malt vinegar|white vinegar|cider vinegar",
         "The acid in vinegar. It adds sharpness and preserves food. Malt vinegar comes from "
         "barley, which contains gluten.", "e260"),
    note("malic acid", "A fruit acid (found in apples). It gives a sour taste.", "e296"),
    note("tartaric acid", "A fruit acid (found in grapes). It gives a sour taste.", "e334"),
    note("phosphoric acid", "A strong acid used in cola drinks for a sharp taste.", "e338"),
    note("sodium phosphates|sodium phosphate|disodium phosphate|trisodium phosphate",
         "Phosphate salts that control sourness and texture.", "e339"),
    note("potassium phosphates|potassium phosphate|dipotassium phosphate",
         "Phosphate salts used to stop powders and creamers from curdling.", "e340"),
    note("calcium phosphates|calcium phosphate|tricalcium phosphate",
         "A source of calcium. It also stops powders from clumping.", "e341"),
    note("lemon juice|lime juice|lemon juice concentrate",
         "Juice from lemons or limes. It adds a sour taste and helps keep food fresh."),

    # ---------- antioxidants ----------
    note("ascorbic acid|vitamin c", "Vitamin C. It is added to protect colour and freshness "
         "(an antioxidant).", "e300"),
    note("sodium ascorbate", "A form of vitamin C used to keep food fresh.", "e301"),
    note("tocopherols|tocopherol|mixed tocopherols|vitamin e|tocopherol-rich extract",
         "Vitamin E. It stops fats and oils from going stale.", "e306|e307"),
    note("rosemary extract", "An extract of the herb rosemary used to stop fats going stale.", "e392"),
    note("tbhq|tertiary butylhydroquinone",
         "A man-made antioxidant that stops cooking oils and fried snacks going stale.", "e319"),
    note("bha|butylated hydroxyanisole",
         "A man-made antioxidant that stops fats going stale.", "e320"),
    note("bht|butylated hydroxytoluene",
         "A man-made antioxidant that stops fats going stale.", "e321"),

    # ---------- emulsifiers, thickeners, gelling agents ----------
    note("lecithin|lecithins|soy lecithin|soya lecithin|sunflower lecithin|rapeseed lecithin",
         "An emulsifier: it keeps oil and water mixed so the texture stays smooth. Soy lecithin "
         "comes from soybeans, which matters for people with a soy allergy.", "e322"),
    note("mono- and diglycerides of fatty acids|mono and diglycerides|mono- and diglycerides|"
         "monoglycerides|mono and diglycerides of fatty acids",
         "An emulsifier that keeps bread soft and stops oil separating. It can be made from plant "
         "or animal fat, which matters for vegetarian or halal diets.", "e471"),
    note("datem|diacetyl tartaric acid esters of mono- and diglycerides",
         "An emulsifier that makes bread dough stronger.", "e472e"),
    note("polyglycerol polyricinoleate|pgpr",
         "An emulsifier made from castor oil. It helps chocolate flow.", "e476"),
    note("sodium stearoyl lactylate|sodium stearoyl-2-lactylate|ssl",
         "An emulsifier that keeps bread and cakes soft.", "e481"),
    note("xanthan gum", "A thickener made by fermenting sugar. It keeps sauces and drinks from "
         "separating.", "e415"),
    note("guar gum", "A thickener made from guar beans. It gives ice cream and sauces a smooth "
         "texture.", "e412"),
    note("locust bean gum|carob bean gum|carob gum",
         "A thickener made from carob tree seeds.", "e410"),
    note("gum arabic|acacia gum", "A natural gum from acacia trees. It thickens and stops "
         "sugar crystals forming.", "e414"),
    note("gellan gum", "A gelling agent made by fermentation. It keeps bits suspended in drinks.", "e418"),
    note("pectin", "A gelling agent from fruit, used to set jams and jellies.", "e440"),
    note("carrageenan", "A thickener made from red seaweed. It is used in dairy products and desserts.",
         "e407"),
    note("agar|agar agar", "A gelling agent made from seaweed. It is a vegetarian alternative "
         "to gelatine.", "e406"),
    note("sodium alginate|alginate", "A thickener made from brown seaweed.", "e401"),
    note("cellulose|microcrystalline cellulose|powdered cellulose",
         "Plant fibre used to add bulk and stop clumping.", "e460"),
    note("methyl cellulose|methylcellulose", "A thickener made from plant fibre.", "e461"),
    note("hydroxypropyl methyl cellulose|hpmc|hypromellose",
         "A thickener made from plant fibre. It is also used for vegetarian capsules.", "e464"),
    note("carboxymethyl cellulose|sodium carboxymethyl cellulose|cellulose gum|cmc",
         "A thickener made from plant fibre.", "e466"),
    note("gelatin|gelatine", "A gelling agent made from animal bones or skin (often pork or beef). "
         "It is not vegetarian or vegan, and may not be halal unless the label says so."),

    # ---------- preservatives ----------
    note("potassium sorbate|sorbic acid", "A preservative that stops mould and yeast from growing.",
         "e202|e200"),
    note("sodium benzoate|benzoic acid", "A preservative used in acidic foods and drinks to stop "
         "germs growing.", "e211|e210"),
    note("sulphur dioxide|sulfur dioxide|sodium metabisulphite|sodium metabisulfite|"
         "potassium metabisulphite|sulphites|sulfites",
         "A sulphite preservative used in dried fruit and wine. Sulphites can trigger asthma in "
         "sensitive people and are a listed allergen.", "e220|e223|e224|e221|e222|e228"),
    note("sodium nitrite", "A preservative in cured meats such as ham and sausages. It keeps the "
         "meat pink and stops dangerous bacteria.", "e250"),
    note("sodium nitrate|potassium nitrate", "A preservative used in cured meats.", "e251|e252"),
    note("calcium propionate|propionic acid", "A preservative that stops mould growing on bread.",
         "e282|e280"),
    note("natamycin", "A natural preservative that stops mould on cheese and sausage skins.", "e235"),
    note("nisin", "A natural preservative made by bacteria, used in cheese.", "e234"),

    # ---------- colours ----------
    note("curcumin|turmeric|turmeric extract",
         "A yellow colour from the turmeric root (a spice).", "e100"),
    note("riboflavin|vitamin b2", "Vitamin B2. It is also used as a yellow colour.", "e101"),
    note("tartrazine", "A man-made yellow colour." + CHILDREN_COLOUR_WARNING, "e102"),
    note("quinoline yellow", "A man-made yellow colour." + CHILDREN_COLOUR_WARNING, "e104"),
    note("sunset yellow|sunset yellow fcf", "A man-made orange colour." + CHILDREN_COLOUR_WARNING, "e110"),
    note("carmoisine|azorubine", "A man-made red colour." + CHILDREN_COLOUR_WARNING, "e122"),
    note("ponceau 4r|ponceau", "A man-made red colour." + CHILDREN_COLOUR_WARNING, "e124"),
    note("allura red|allura red ac", "A man-made red colour." + CHILDREN_COLOUR_WARNING, "e129"),
    note("carmine|cochineal|carminic acid",
         "A red colour made from crushed insects. It is not vegetarian or vegan.", "e120"),
    note("erythrosine", "A man-made pink-red colour, used in a few foods such as cocktail cherries.",
         "e127"),
    note("brilliant blue|brilliant blue fcf", "A man-made blue colour.", "e133"),
    note("indigo carmine|indigotine", "A man-made blue colour.", "e132"),
    note("chlorophyll|chlorophylls|copper chlorophyll|copper chlorophyllin",
         "A green colour from plants.", "e140|e141"),
    note("caramel colour|caramel color|plain caramel|caramel colouring",
         "A brown colouring made by heating sugar.", "e150a|e150b|e150c|e150d"),
    note("beta-carotene|beta carotene|carotenes|mixed carotenes",
         "An orange colouring, the same pigment that makes carrots orange.", "e160a"),
    note("annatto|annatto extract|bixin|norbixin",
         "A natural orange-yellow colouring from annatto seeds.", "e160b"),
    note("paprika extract|paprika oleoresin|capsanthin",
         "A red-orange colour taken from paprika peppers.", "e160c"),
    note("lycopene", "A red colour from tomatoes.", "e160d"),
    note("beetroot red|betanin|beetroot juice concentrate",
         "A red-purple colour made from beetroot.", "e162"),
    note("anthocyanins|grape skin extract", "Purple-red colours found in berries and grapes.", "e163"),
    note("calcium carbonate", "Chalk. It is added as a source of calcium or to stop powders "
         "clumping.", "e170"),
    note("titanium dioxide", "A white colour. It has been banned as a food additive in the "
         "European Union since 2022, but is still allowed in some other countries.", "e171"),
    note("iron oxides|iron oxide", "Natural mineral colours (red, yellow or black).", "e172"),

    # ---------- flavour ----------
    note("monosodium glutamate|msg|glutamate",
         "A flavour enhancer that gives a savoury (umami) taste.", "e621"),
    note("disodium guanylate", "A flavour enhancer often used with MSG. It can be made from "
         "fish, meat or by fermentation.", "e627"),
    note("disodium inosinate", "A flavour enhancer often used with MSG. It can be made from "
         "meat, fish or by fermentation.", "e631"),
    note("disodium 5'-ribonucleotides|disodium ribonucleotides|ribonucleotides",
         "A mix of savoury flavour enhancers, often used with MSG.", "e635"),
    note("yeast extract|autolysed yeast|autolyzed yeast extract",
         "A savoury flavouring made from yeast. It naturally contains glutamates (umami taste)."),
    note("hydrolysed vegetable protein|hydrolyzed vegetable protein|hvp",
         "A savoury flavouring made by breaking down plant protein, often from soy or wheat."),
    note("natural flavouring|natural flavourings|natural flavour|natural flavor|natural flavors|"
         "flavouring|flavourings|flavour|flavor|flavors|flavours|natural flavouring substances|"
         "added flavours|added flavors",
         "Flavour added to the food. The exact source is usually not listed."),
    note("nature identical flavouring|nature identical flavouring substances|nature identical flavour",
         "Flavour made in a factory to be chemically the same as a natural flavour."),
    note("artificial flavour|artificial flavor|artificial flavouring|artificial flavourings",
         "Flavour made in a factory to taste like something else."),
    note("smoke flavouring|smoke flavour|liquid smoke", "Flavour made from smoke to give a smoky taste."),
    note("vanilla extract|vanilla|vanillin|vanilla flavouring",
         "Vanilla flavouring. Vanillin is the main flavour of vanilla and is often made artificially."),
    note("spices|spice|mixed spices|spice extract|spice extracts",
         "Dried seeds, roots or bark used for flavour, such as pepper or cumin."),
    note("herbs|mixed herbs|dried herbs", "Dried leaves used for flavour, such as oregano or basil."),
    note("onion powder|dried onion|onion|garlic powder|dried garlic|garlic",
         "Onion or garlic, often dried and ground, used for flavour."),
    note("paprika|chilli|chili|chilli powder|chili powder|black pepper|pepper|red chilli|cayenne",
         "A spice made from dried peppers. It adds colour and heat or flavour."),
    note("cocoa butter|cocoa mass|cocoa powder|cocoa|cacao|cocoa solids|chocolate|dark chocolate",
         "Fat or solids from cocoa beans. They give chocolate its flavour and smooth melt."),
    note("milk chocolate", "Chocolate made with milk powder. It contains milk (an allergen)."),
    note("caffeine", "A stimulant found in coffee, tea and energy drinks. Large amounts are not "
         "recommended for children or during pregnancy."),
    note("taurine", "An amino acid added to energy drinks."),

    # ---------- other ----------
    note("water|filtered water|purified water", "Water.", loose=False),
    note("carbonated water|sparkling water", "Water with carbon dioxide gas added to make it fizzy."),
    note("carbon dioxide", "The gas that makes drinks fizzy.", "e290"),
    note("calcium chloride", "A salt that keeps canned vegetables and tofu firm.", "e509"),
    note("calcium sulphate|calcium sulfate", "A mineral salt used to set tofu.", "e516"),
    note("silicon dioxide|silica", "An anti-caking agent that stops powders clumping.", "e551"),
    note("magnesium stearate", "An anti-caking agent used in tablets and powders.", "e470b"),
    note("dimethylpolysiloxane|dimethicone",
         "An anti-foaming agent used in frying oil.", "e900"),
    note("beeswax", "A glazing agent made by bees. It gives sweets a shiny coat.", "e901"),
    note("carnauba wax", "A glazing agent from the leaves of a palm tree.", "e903"),
    note("shellac", "A glazing agent made from a resin produced by lac insects. It is not vegan.",
         "e904"),
    note("l-cysteine|cysteine", "A flour treatment agent. It can be made from feathers or hair, "
         "or by fermentation.", "e920"),
    note("propylene glycol", "A liquid used to carry flavours and keep food moist.", "e1520"),
    note("vitamins|vitamin a|vitamin d|vitamin d3|vitamin b12|vitamin b6|folic acid|niacin|"
         "thiamin|thiamine|vitamin b1|pantothenic acid|biotin|vitamin k",
         "A vitamin added to make the food more nutritious."),
    note("iron|ferrous sulphate|ferrous fumarate|reduced iron|zinc|zinc oxide|minerals|"
         "calcium|magnesium|potassium iodide",
         "A mineral added to make the food more nutritious."),
    note("coconut milk|coconut cream", "A creamy liquid pressed from coconut flesh. It is "
         "plant-based, not dairy."),
    note("almond milk|soy milk|soya milk|oat milk|rice milk|almond drink|soya drink|oat drink",
         "A plant-based milk alternative. Almond milk contains tree nuts and soy milk contains soy."),
    note("tomato paste|tomato puree|tomato powder|tomatoes|tomato",
         "Tomatoes, often cooked down into a thick paste."),
    note("collagen", "A protein from animal skin or bones. It is not vegetarian."),
)


def _build_indexes() -> tuple[dict[str, IngredientNote], dict[str, IngredientNote], list[str]]:
    name_index: dict[str, IngredientNote] = {}
    code_index: dict[str, IngredientNote] = {}
    for ingredient_note in INGREDIENT_NOTES:
        for name in ingredient_note.names:
            name_index.setdefault(name, ingredient_note)
        for code in ingredient_note.codes:
            code_index.setdefault(code, ingredient_note)
    loose_names = sorted(
        (name for name, item in name_index.items() if item.loose), key=len, reverse=True
    )
    return name_index, code_index, loose_names


_NAME_INDEX, _CODE_INDEX, _LOOSE_NAMES = _build_indexes()
_LOOSE_NAME_PATTERNS = [(name, re.compile(rf"\b{re.escape(name)}\b")) for name in _LOOSE_NAMES]
E_CODE_PATTERN = re.compile(r"(?:e|ins)\s?-?(\d{3,4})([a-i]?)(?:\s?\(?([ivx]{1,4})\)?)?")


def code_variants(code_match: re.Match) -> list[str]:
    """'E322(i)' -> ['e322i', 'e322']; 'E160a' -> ['e160a', 'e160']."""
    digits, letter, roman = code_match.group(1), code_match.group(2), code_match.group(3) or ""
    variants = [f"e{digits}{letter}{roman}", f"e{digits}{letter}", f"e{digits}"]
    return list(dict.fromkeys(variants))  # remove duplicates, keep order


def lookup_ingredient(term: str) -> Optional[IngredientNote]:
    """Find the built-in note for an ingredient name or an E-number / INS code."""
    cleaned = re.sub(r"\s+", " ", term.strip().lower())
    if not cleaned:
        return None

    code_match = E_CODE_PATTERN.fullmatch(cleaned)
    if code_match:
        return next((_CODE_INDEX[code] for code in code_variants(code_match) if code in _CODE_INDEX), None)
    for candidate in _bracket_variants(cleaned):  # "vegetable oil (palm)" -> "palm oil" first
        if candidate in _NAME_INDEX:
            return _NAME_INDEX[candidate]
    for name, pattern in _LOOSE_NAME_PATTERNS:  # longest first, so "cocoa butter" beats "butter"
        if pattern.search(cleaned):
            return _NAME_INDEX[name]
    return None


def _bracket_variants(cleaned: str) -> list[str]:
    """'vegetable oil (palm)' -> ['palm oil', 'vegetable oil (palm)']."""
    match = re.fullmatch(r"(.+?)\s*\((.+)\)", cleaned)
    if not match:
        return [cleaned]
    outer, inner = match.group(1).strip(), match.group(2).strip()
    return [f"{inner} {outer.split()[-1]}", cleaned]


def known_note_count() -> int:
    return len(INGREDIENT_NOTES)
