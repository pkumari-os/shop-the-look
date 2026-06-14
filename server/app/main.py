from fastapi import FastAPI

app = FastAPI(
    title="ShopTheLook",
    version="1.0.0",
    description="Fashion identification and product search",
)


@app.get("/health")
async def health() -> dict:
    return {"status": "healthy"}
