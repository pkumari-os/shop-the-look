from pydantic import BaseModel, ConfigDict, Field, HttpUrl


VALID_GENDERS = {"women", "men", "unisex", "girls", "boys"}


class IdentifiedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = None
    color: str | None = None
    pattern: str | None = None
    fabric: str | None = None
    brand_cues: str | None = None
    style: str | None = None
    gender: str | None = None  # women | men | unisex | girls | boys
    confidence: float = Field(ge=0.0, le=1.0)


class ProductMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str = Field(max_length=200)
    retailer: str
    retailer_display: str
    price_cents: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    image_url: HttpUrl
    product_url: HttpUrl
    category: str | None = None
    color: str | None = None
    brand: str | None = None
    in_stock: bool
    score: float | None = None


class FashionSigLIPResult(BaseModel):
    garment_vector: list[float]
    top_k: dict[str, list[str]]
