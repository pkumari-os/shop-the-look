from pydantic import BaseModel, ConfigDict, Field


class ClickCoordinates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)


class IdentifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    imageId: str = Field(min_length=1)
    click: ClickCoordinates


class UploadResponse(BaseModel):
    imageId: str
    url: str
