# Fashion Taxonomy Specification

**Version:** 1.0
**Scope:** Canonical fashion vocabulary for the entire ShopTheLook pipeline.
**Status:** Authoritative. Any change here must be merged before consuming components are updated.
**Consumers:** FashionSigLIPClassifier, QwenVLAnalyzer prompt builder, GoogleShoppingSearcher, EbayBrowseSearcher, EtsySearcher, LocalCatalogSearcher payload schema, CacheManager canonical attrs, UI facet chips.

> Reference: `docs/implementation_plan_shopthelook.md` task S-01.

---

## 1. Purpose

A single closed vocabulary used everywhere fashion attributes appear. The taxonomy:

- Gives FashionSigLIP a fixed set of candidate labels for zero-shot classification.
- Constrains the VLM's JSON output to a known set of strings.
- Makes cache keys, search queries, and Qdrant filters deterministic.
- Lets the UI render predictable facet chips and breadcrumbs.

Without a single source, label drift across modules causes silent quality regressions: lowered cache hit rate, missed Qdrant filter matches, mismatched UI labels, and irreproducible QA assessments.

---

## 2. File Format

**Location:** `data/taxonomy/fashion_taxonomy.json`
**Schema:** JSON object with exactly five top-level keys.

```json
{
  "category": ["t-shirt", "tank top", "..."],
  "pattern":  ["solid", "floral", "..."],
  "fabric":   ["cotton", "linen", "..."],
  "color":    ["red", "navy", "..."],
  "style":    ["boho", "minimalist", "..."]
}
```

### 2.1 Rules

1. Every value is an array of non-empty, all-lowercase strings.
2. No duplicate strings within an axis.
3. No leading/trailing whitespace.
4. Multi-word labels use single ASCII spaces (`"midi dress"`, not `"midi-dress"` or `"midi_dress"`). FashionSigLIP was trained on natural English; underscore variants degrade zero-shot recall.
5. Avoid abbreviations (`"long sleeve"` not `"ls"`). Abbreviations rarely match retailer titles.
6. Strings must be unique **within** an axis. Strings **may** repeat across axes (e.g., "red" can be both a `color` and theoretically a brand-named `style` — that's fine, the axes are independent namespaces).
7. Each axis must contain at least 5 entries (so top-K=5 is always satisfiable).
8. The file is sorted alphabetically within each axis for reviewability (the loader does not depend on order).

### 2.2 Pydantic Model (`server/app/taxonomy/loader.py`)

```python
class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    category: list[str]
    pattern: list[str]
    fabric: list[str]
    color: list[str]
    style: list[str]

    @model_validator(mode="after")
    def _check(self) -> "Taxonomy":
        for axis_name, values in self.__dict__.items():
            if len(values) < 5:
                raise ValueError(f"{axis_name} must have ≥ 5 entries")
            if len(set(values)) != len(values):
                raise ValueError(f"{axis_name} contains duplicates")
            for v in values:
                if v != v.lower() or v.strip() != v or not v:
                    raise ValueError(f"{axis_name} has invalid value: {v!r}")
        return self
```

### 2.3 Validator Script

`scripts/validate_taxonomy.py` exits non-zero on any rule violation and prints a clear error. It is run in CI on every PR that touches the taxonomy file.

---

## 3. Seed Vocabulary (v1.0)

Total ≈340 strings. These are starting values; refinement is expected after S-16 QA reveals which labels recur.

### 3.1 `category` (≈200 entries)

Organized by group in this doc for readability; **stored flat** in the JSON.

**Tops:** `t-shirt`, `tank top`, `blouse`, `button-up shirt`, `polo shirt`, `crop top`, `tunic`, `camisole`, `bodysuit`, `henley`, `sweatshirt`, `hoodie`, `pullover`, `cardigan`, `turtleneck`, `mock neck`, `sweater vest`, `wrap top`, `peplum top`, `off-shoulder top`.

**Bottoms:** `jeans`, `skinny jeans`, `straight jeans`, `bootcut jeans`, `wide-leg jeans`, `mom jeans`, `boyfriend jeans`, `cargo pants`, `chinos`, `slacks`, `dress pants`, `joggers`, `sweatpants`, `leggings`, `yoga pants`, `bike shorts`, `denim shorts`, `bermuda shorts`, `cargo shorts`, `athletic shorts`.

**Dresses & skirts:** `mini dress`, `midi dress`, `maxi dress`, `sundress`, `slip dress`, `wrap dress`, `bodycon dress`, `shift dress`, `shirt dress`, `sweater dress`, `cocktail dress`, `evening gown`, `mini skirt`, `midi skirt`, `maxi skirt`, `pencil skirt`, `pleated skirt`, `a-line skirt`, `denim skirt`, `wrap skirt`.

**Outerwear:** `denim jacket`, `leather jacket`, `bomber jacket`, `moto jacket`, `varsity jacket`, `trucker jacket`, `field jacket`, `windbreaker`, `puffer jacket`, `parka`, `peacoat`, `trench coat`, `car coat`, `overcoat`, `duster coat`, `cape`, `poncho`, `blazer`, `sport coat`, `vest`.

**Suits & formalwear:** `suit`, `tuxedo`, `pantsuit`, `jumpsuit`, `romper`, `overalls`.

**Footwear:** `sneakers`, `running shoes`, `high-top sneakers`, `slip-on sneakers`, `loafers`, `oxfords`, `derby shoes`, `boat shoes`, `mules`, `ballet flats`, `pointed flats`, `pumps`, `stiletto heels`, `block heels`, `wedge heels`, `ankle boots`, `combat boots`, `chelsea boots`, `knee-high boots`, `over-the-knee boots`, `cowboy boots`, `hiking boots`, `rain boots`, `sandals`, `slides`, `flip-flops`, `espadrilles`, `clogs`.

**Bags:** `tote bag`, `shoulder bag`, `crossbody bag`, `clutch`, `evening bag`, `bucket bag`, `hobo bag`, `satchel`, `backpack`, `mini backpack`, `belt bag`, `waist pack`, `weekender bag`, `duffel bag`, `briefcase`.

**Accessories:** `belt`, `scarf`, `pashmina`, `tie`, `bow tie`, `pocket square`, `sunglasses`, `eyeglasses`, `fedora`, `bucket hat`, `beanie`, `baseball cap`, `beret`, `headband`, `hair clip`, `watch`, `bracelet`, `necklace`, `pendant`, `earrings`, `ring`, `gloves`, `mittens`.

**Underwear & loungewear:** `bra`, `bralette`, `sports bra`, `briefs`, `boxer briefs`, `boxers`, `boyshorts`, `thong`, `slip`, `chemise`, `nightgown`, `pajamas`, `robe`, `loungewear set`.

**Swimwear:** `one-piece swimsuit`, `bikini top`, `bikini bottom`, `tankini`, `swim trunks`, `board shorts`, `cover-up`, `rash guard`.

### 3.2 `pattern` (≈40 entries)

`solid`, `striped`, `pinstripe`, `plaid`, `tartan`, `houndstooth`, `windowpane`, `gingham`, `checkered`, `polka dot`, `floral`, `paisley`, `tropical`, `botanical`, `animal print`, `leopard print`, `zebra print`, `snake print`, `cow print`, `camo`, `tie-dye`, `ombre`, `gradient`, `colorblock`, `geometric`, `abstract`, `chevron`, `argyle`, `fair isle`, `nautical`, `graphic print`, `text print`, `logo print`, `embroidered`, `sequined`, `metallic`, `iridescent`, `lace`, `mesh`, `crochet`.

### 3.3 `fabric` (≈30 entries)

`cotton`, `linen`, `denim`, `wool`, `cashmere`, `merino`, `silk`, `satin`, `chiffon`, `velvet`, `corduroy`, `tweed`, `flannel`, `jersey`, `knit`, `terry cloth`, `fleece`, `polyester`, `nylon`, `spandex`, `lycra`, `viscose`, `rayon`, `modal`, `leather`, `suede`, `faux leather`, `faux fur`, `down`, `mesh fabric`.

### 3.4 `color` (≈50 entries)

`black`, `white`, `cream`, `ivory`, `beige`, `tan`, `khaki`, `brown`, `chocolate`, `camel`, `gray`, `charcoal`, `silver`, `red`, `crimson`, `burgundy`, `maroon`, `coral`, `pink`, `blush`, `rose`, `magenta`, `fuchsia`, `purple`, `lavender`, `violet`, `plum`, `blue`, `navy`, `cobalt`, `royal blue`, `sky blue`, `teal`, `turquoise`, `aqua`, `mint`, `green`, `olive`, `sage`, `emerald`, `forest green`, `yellow`, `mustard`, `gold`, `orange`, `rust`, `peach`, `multicolor`, `pastel`, `neon`.

### 3.5 `style` (≈20 entries)

`casual`, `formal`, `business casual`, `streetwear`, `athleisure`, `sportswear`, `boho`, `bohemian`, `minimalist`, `preppy`, `vintage`, `retro`, `gothic`, `grunge`, `punk`, `romantic`, `edgy`, `cottagecore`, `y2k`, `coastal`.

---

## 4. Versioning & Evolution

- The taxonomy is **versioned implicitly by file content**. There is no `version` field inside the JSON; the file hash is the version.
- Any change to the file is a **schema version bump** for the `vision` and `search` caches. The cache reader compares the current taxonomy hash against the hash stored at write time; on mismatch, the entry is treated as a miss.
- This is implemented as follows in `CacheManager`:
  ```python
  TAXONOMY_HASH = sha256(taxonomy_file_bytes).hexdigest()[:16]
  # written into each cache sidecar; checked on read
  ```
- Reason: if a label is added, removed, or renamed, downstream `IdentifiedItem`s may no longer round-trip through the validators, so old cache entries must be invalidated automatically.

---

## 5. Editing Workflow

1. Open a PR titled `taxonomy: <what changed>`.
2. Edit `data/taxonomy/fashion_taxonomy.json`.
3. Run `python scripts/validate_taxonomy.py` locally.
4. Run the FashionSigLIP unit tests (they re-embed text labels at startup; a typo will be caught here).
5. Self-review the diff against the rules in Section 2.1.
6. After merge, `data/generated/ecommerce/cache/` should be cleared in any running environment (the schema-version check will mark old entries as misses, but explicit clearing avoids disk waste).

---

## 6. Anti-Patterns (Do Not Do)

- **Do not** inline taxonomy strings as literals in any module other than `app/taxonomy/`. If FashionSigLIP needs labels, it loads them from `Taxonomy`. If the VLM prompt mentions categories, it interpolates from `Taxonomy`.
- **Do not** auto-generate taxonomy from product catalogs. The catalog has noisy retailer-specific labels ("dressy dress", "mini-est mini") that pollute the vocabulary.
- **Do not** add new axes (e.g. `fit`, `season`, `occasion`) without first updating this spec and the `Taxonomy` Pydantic model. Silent additions break the strict-extra-forbid loader.
- **Do not** translate the taxonomy. Multilingual is post-MVP.

---

## 7. Open Questions (Tracked for v1.1)

- Whether to add a `fit` axis (`slim`, `regular`, `relaxed`, `oversized`).
- Whether `style` should split into `aesthetic` and `occasion`.
- Whether category should become hierarchical (`tops > t-shirt`) for better Qdrant filtering. Decision criterion: only if Qdrant filter accuracy is measurably hurt without it during S-16 QA.

These do not block v1.0.
