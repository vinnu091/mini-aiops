"""Application entry point for the Mini AIOps API."""

from fastapi import FastAPI

from app.api.routes import router

app = FastAPI(title="Mini AIOps", version="0.1.0")
app.include_router(router)
