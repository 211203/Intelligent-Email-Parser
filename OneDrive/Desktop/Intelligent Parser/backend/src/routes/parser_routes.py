# backend/src/routes/parser_routes.py
import logging
try:
    from ..controllers.parser_controller import router as parser_router
    logging.info("Successfully imported parser_router from controllers")
except ImportError as e:
    logger = logging.getLogger(__name__)
    logger.critical(f"Failed import: {e}", exc_info=True)
    raise ImportError("Could not import parser_router") from e
__all__ = ["parser_router"]
