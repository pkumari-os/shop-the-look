from app.core.exceptions import (
    DrillDownError,
    FashionClipUnavailableError,
    GenerationTimeoutError,
    ProviderError,
    SearchError,
    StorageError,
    ValidationError,
    VisionError,
)


def test_exception_hierarchy():
    assert issubclass(ValidationError, DrillDownError)
    assert issubclass(ProviderError, DrillDownError)
    assert issubclass(VisionError, ProviderError)
    assert issubclass(SearchError, ProviderError)
    assert issubclass(FashionClipUnavailableError, ProviderError)
    assert issubclass(GenerationTimeoutError, DrillDownError)
    assert issubclass(StorageError, DrillDownError)


def test_error_attributes():
    err = VisionError("vision_unavailable", "Ollama not running", retryable=True)
    assert err.code == "vision_unavailable"
    assert err.message == "Ollama not running"
    assert err.retryable is True
    assert str(err) == "Ollama not running"


def test_default_not_retryable():
    err = StorageError("not_found", "File missing")
    assert err.retryable is False
