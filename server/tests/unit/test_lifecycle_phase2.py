from types import SimpleNamespace

from app.core.lifecycle import bootstrap_qdrant


def test_bootstrap_qdrant_rebuilds_ecommerce_service(monkeypatch, test_settings):
    calls: list[object] = []

    class FakeWrapper:
        def __init__(self, *args, **kwargs):
            pass

        def bootstrap_collections(self):
            return None

    def fake_build(settings, storage, cache, queue, *, qdrant_wrapper=None, **kwargs):
        calls.append(qdrant_wrapper)
        return object()

    app = SimpleNamespace(
        state=SimpleNamespace(
            storage=object(),
            cache=object(),
            generation_queue=object(),
            ecommerce_service=object(),
        )
    )

    monkeypatch.setattr("app.core.lifecycle.QdrantWrapper", FakeWrapper)
    monkeypatch.setattr("app.core.lifecycle.build_ecommerce_service", fake_build)

    bootstrap_qdrant(app, test_settings)

    assert app.state.qdrant is not None
    assert calls[-1] is app.state.qdrant
