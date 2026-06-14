class DrillDownError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        self.code = code
        self.message = message
        self.retryable = retryable
        super().__init__(message)


class ValidationError(DrillDownError):
    pass


class ProviderError(DrillDownError):
    pass


class ImageGenError(ProviderError):
    """Future: Explainer variant image generation failures."""

    pass


class VisionError(ProviderError):
    pass


class SearchError(ProviderError):
    pass


class FashionClipUnavailableError(ProviderError):
    pass


class GenerationTimeoutError(DrillDownError):
    pass


class StorageError(DrillDownError):
    pass
