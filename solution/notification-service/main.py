"""
Main FastAPI application entry point.
Sets up the notification service with all middleware and routes.
"""
import logging
import structlog
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from api.v1.routes import router as v1_router
from utils.config import get_settings
# Simplified observability - basic logging setup
from database.connection import init_db, close_db


# Setup basic logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = structlog.get_logger(__name__)

settings = get_settings()

# OpenAPI tags for organizing endpoints in Swagger UI
tags_metadata = [
    {
        "name": "health",
        "description": "Health check endpoints for monitoring and load balancer probes",
    },
    {
        "name": "notifications",
        "description": "Send and manage notification delivery with status tracking",
    },
    {
        "name": "templates",
        "description": "Manage notification templates and content for different message types",
    },
    {
        "name": "preferences",
        "description": "User notification preferences and settings management",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager"""
    # Startup
    logger.info("Starting notification service", version=settings.api_version)
    
    # Initialize database
    await init_db()
    logger.info("Database initialized")
    
    # Monitoring setup simplified for this demo
    logger.info("Service started")
    
    yield
    
    # Shutdown
    logger.info("Shutting down notification service")
    await close_db()


# Create FastAPI application
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    openapi_tags=tags_metadata,
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)

# FastAPI instrumentation simplified for this demo


# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.debug else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Add request logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all HTTP requests"""
    logger.info(
        "Request received",
        method=request.method,
        url=str(request.url),
        client_ip=request.client.host if request.client else None
    )
    
    response = await call_next(request)
    
    logger.info(
        "Request completed",
        method=request.method,
        url=str(request.url),
        status_code=response.status_code
    )
    
    return response


# Add error handling middleware
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler"""
    logger.error(
        "Unhandled exception",
        error=str(exc),
        error_type=type(exc).__name__,
        url=str(request.url),
        method=request.method,
        exc_info=True
    )
    
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "error_code": "INTERNAL_ERROR"
        }
    )


# Include API routes
app.include_router(v1_router)


# Metrics endpoint
@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint"""
    if not settings.enable_prometheus_metrics:
        return JSONResponse(
            status_code=404,
            content={"detail": "Metrics not enabled"}
        )
    
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )


# Health check endpoints (also defined in routes for API documentation)
@app.get("/health")
async def health():
    """Basic health check"""
    return {"status": "ok", "service": "notification-service"}


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        log_level=settings.log_level.lower()
    )