
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as incident_router
from app.services.logger import logger
from app.api.feature import router as feature_router

app = FastAPI(
    title="Advance AI Software Solutions",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(feature_router)
app.include_router(incident_router)


@app.get("/")
async def root():

    logger.info(
        "Advance AI Software Solutions is running"
    )

    return {
        "message": "Advance AI Software Solutions is running"
    }
