from fastapi import FastAPI
from src.instrumentation import setup_instrumentation, instrument_app
from src.routes import router
setup_instrumentation()
app = FastAPI(title="Translation Backend", version="1.0.0")
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

instrument_app(app)