import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

import flights
from database import pool
from routers import (
    activity,
    drone,
    garden,
    gardens,
    inspections,
    monitoring,
    plants,
    processing,
    schedule,
)


def operation_id(route: APIRoute) -> str:
    """Name operations "<tag>-<function>" so the generated frontend client gets clean names,
    e.g. processing-analyse_uploaded_frame -> processingAnalyseUploadedFrame()."""
    return f"{route.tags[0]}-{route.name}"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    pool.open()
    # Flies each garden's scheduled inspection flights
    scheduler = asyncio.create_task(flights.run())
    yield
    _ = scheduler.cancel()
    pool.close()


app = FastAPI(generate_unique_id_function=operation_id, lifespan=lifespan)

# Allow your Next.js dev server to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(processing.router)
app.include_router(plants.router)
app.include_router(gardens.router)
app.include_router(monitoring.router)
app.include_router(garden.router)
app.include_router(inspections.router)
app.include_router(drone.router)
app.include_router(schedule.router)
app.include_router(activity.router)


@app.get("/", tags=["system"])
def read_root():
    return {"status": "ok"}


@app.get("/api/hello", tags=["system"])
def hello():
    return {"message": "Hello from FastAPI"}
