import json
from pathlib import Path

import pytest

from app.taxonomy.loader import Taxonomy, load_taxonomy, reset_taxonomy_cache


@pytest.fixture(autouse=True)
def clear_taxonomy_cache():
    reset_taxonomy_cache()
    yield
    reset_taxonomy_cache()


@pytest.fixture()
def taxonomy_path(tmp_path):
    data = {
        "category": ["dress", "jeans", "jacket", "shirt", "skirt"],
        "pattern": ["solid", "striped", "floral", "plaid", "polka dot"],
        "fabric": ["cotton", "linen", "denim", "wool", "silk"],
        "color": ["red", "blue", "green", "black", "white"],
        "style": ["casual", "formal", "boho", "vintage", "minimalist"],
    }
    path = tmp_path / "taxonomy.json"
    path.write_text(json.dumps(data))
    return path


def test_load_taxonomy_returns_same_object(taxonomy_path):
    t1 = load_taxonomy(taxonomy_path)
    t2 = load_taxonomy(taxonomy_path)
    assert t1 is t2


def test_load_committed_taxonomy_file():
    repo_root = Path(__file__).resolve().parents[3]
    path = repo_root / "data" / "taxonomy" / "fashion_taxonomy.json"
    taxonomy = load_taxonomy(path)
    assert "midi dress" in taxonomy.category
    assert len(taxonomy.color) >= 5


def test_rejects_duplicate(taxonomy_path):
    data = json.loads(taxonomy_path.read_text())
    data["color"] = ["red", "red", "blue", "green", "black", "white"]
    taxonomy_path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="duplicate"):
        load_taxonomy(taxonomy_path)


def test_rejects_uppercase(taxonomy_path):
    data = json.loads(taxonomy_path.read_text())
    data["color"][0] = "Red"
    taxonomy_path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_taxonomy(taxonomy_path)


def test_rejects_fewer_than_five(taxonomy_path):
    data = json.loads(taxonomy_path.read_text())
    data["style"] = ["casual", "formal", "boho"]
    taxonomy_path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_taxonomy(taxonomy_path)


def test_rejects_missing_axis(taxonomy_path):
    data = json.loads(taxonomy_path.read_text())
    del data["fabric"]
    taxonomy_path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="missing"):
        load_taxonomy(taxonomy_path)


def test_same_label_across_axes_allowed(taxonomy_path):
    data = json.loads(taxonomy_path.read_text())
    data["style"] = ["red", "casual", "formal", "boho", "vintage"]
    taxonomy_path.write_text(json.dumps(data))
    taxonomy = load_taxonomy(taxonomy_path)
    assert "red" in taxonomy.style
    assert "red" in taxonomy.color
