from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from routers import monitoring, processing


def operation_id(route: APIRoute) -> str:
    """Name operations "<tag>-<function>" so the generated frontend client gets clean names,
    e.g. processing-analyse_uploaded_frame -> processingAnalyseUploadedFrame()."""
    return f"{route.tags[0]}-{route.name}"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    monitoring.create_tables()
    yield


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
app.include_router(monitoring.router)


@app.get("/", tags=["system"])
def read_root():
    return {"status": "ok"}


@app.get("/api/hello", tags=["system"])
def hello():
    return {"message": "Hello from FastAPI"}
