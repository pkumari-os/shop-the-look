import pytest
from pydantic import ValidationError as PydanticValidationError

from app.models.domain import IdentifiedItem, ProductMatch
from app.models.requests import ClickCoordinates, IdentifyRequest


class TestClickCoordinates:
    def test_valid(self):
        c = ClickCoordinates(x=0.5, y=0.5)
        assert c.x == 0.5

    def test_negative_x_rejected(self):
        with pytest.raises(PydanticValidationError):
            ClickCoordinates(x=-0.1, y=0.5)

    def test_over_one_rejected(self):
        with pytest.raises(PydanticValidationError):
            ClickCoordinates(x=0.5, y=1.1)

    def test_unknown_fields_rejected(self):
        with pytest.raises(PydanticValidationError):
            ClickCoordinates(x=0.5, y=0.5, z=0.5)

    def test_boundary_values(self):
        c = ClickCoordinates(x=0.0, y=1.0)
        assert c.x == 0.0
        assert c.y == 1.0


class TestIdentifyRequest:
    def test_valid(self):
        r = IdentifyRequest(imageId="abc123", click={"x": 0.5, "y": 0.5})
        assert r.imageId == "abc123"

    def test_empty_image_id_rejected(self):
        with pytest.raises(PydanticValidationError):
            IdentifyRequest(imageId="", click={"x": 0.5, "y": 0.5})

    def test_unknown_fields_rejected(self):
        with pytest.raises(PydanticValidationError):
            IdentifyRequest(imageId="abc", click={"x": 0.5, "y": 0.5}, extra="bad")


class TestIdentifiedItem:
    def test_valid_with_all_fields(self):
        item = IdentifiedItem(
            category="midi dress",
            color="red",
            pattern="floral",
            fabric="cotton",
            brand_cues="Zara",
            style="boho",
            confidence=0.85,
        )
        assert item.category == "midi dress"

    def test_all_null_fields_valid_model(self):
        """All-null is a valid model. Service layer treats it as no_item."""
        item = IdentifiedItem(confidence=0.1)
        assert item.category is None
        assert item.color is None

    def test_confidence_out_of_range(self):
        with pytest.raises(PydanticValidationError):
            IdentifiedItem(confidence=1.5)

    def test_unknown_fields_rejected(self):
        with pytest.raises(PydanticValidationError):
            IdentifiedItem(confidence=0.5, mood="happy")


class TestProductMatch:
    @pytest.fixture()
    def valid_product(self):
        return {
            "id": "abc123",
            "title": "Red Floral Midi Dress",
            "retailer": "ebay",
            "retailer_display": "eBay",
            "price_cents": 2999,
            "currency": "USD",
            "image_url": "https://example.com/img.jpg",
            "product_url": "https://example.com/product",
            "in_stock": True,
        }

    def test_valid(self, valid_product):
        p = ProductMatch(**valid_product)
        assert p.price_cents == 2999

    def test_zero_price_rejected(self, valid_product):
        valid_product["price_cents"] = 0
        with pytest.raises(PydanticValidationError):
            ProductMatch(**valid_product)

    def test_negative_price_rejected(self, valid_product):
        valid_product["price_cents"] = -100
        with pytest.raises(PydanticValidationError):
            ProductMatch(**valid_product)

    def test_invalid_currency_too_short(self, valid_product):
        valid_product["currency"] = "US"
        with pytest.raises(PydanticValidationError):
            ProductMatch(**valid_product)
