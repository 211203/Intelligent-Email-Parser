# backend/src/main.py

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.routes.parser_routes import parser_router

import logging
from fastapi import FastAPI
from contextlib import asynccontextmanager
from dotenv import load_dotenv
load_dotenv()

# Import the router from your routes file
from src.routes.parser_routes import parser_router

# --- Configuration ---
logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# --- App Lifecycle (Optional: for startup/shutdown tasks) ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Code to run on startup
    log.info("Starting up the Intelligent Parser API...")
    # Example: Initialize database connections, load models, etc.
    # Check if essential services (like Ollama) are reachable?
    yield
    # Code to run on shutdown
    log.info("Shutting down the Intelligent Parser API...")
    # Example: Close database connections, clean up resources

# --- Create FastAPI App ---
app = FastAPI(
    title="Intelligent Parser API",
    description="API for fetching emails or processing uploaded files and extracting structured data using Ollama.",
    version="1.0.0",
    lifespan=lifespan # Include the lifespan context manager
)

# --- Include Routers ---
# Include the parser router with its defined prefix
app.include_router(parser_router)
log.info(f"Included parser router with prefix: {parser_router.prefix}")

# --- Root Endpoint (Optional: for health check/info) ---
@app.get("/", tags=["Health Check"])
async def read_root():
    """Provides basic API information."""
    return {
        "message": "Welcome to the Intelligent Parser API!",
        "version": app.version,
        "docs_url": "/docs",
        "redoc_url": "/redoc"
        }

# --- Running the App (Instructions) ---
# To run this application locally:
# 1. Ensure you have all dependencies installed:
#    pip install fastapi uvicorn python-multipart requests python-dotenv # Add others (pdf reader, zoho client?)
# 2. Make sure your Ollama instance is running (default: http://localhost:11434).
# 3. Place your clients.json file correctly.
# 4. Ensure your email_fetch.py, ollama_parser.py, client_keywords_loader.py,
#    and file_reader.py are correctly placed in backend/src/services and backend/src/utils.
# 5. Run using Uvicorn from the 'backend' directory:
#    uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
#
#    (Adjust host and port as needed. --reload is for development.)

if __name__ == "_main_":
    # This block allows running with python src/main.py for simple testing,
    # but using uvicorn is recommended for production/development.
    import uvicorn
    print("Running FastAPI app with Uvicorn...")
    print("Access the API docs at http://localhost:8000/docs")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True) # Matches the command above









#############################################################################