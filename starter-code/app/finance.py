from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from starlette.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

finance_router = APIRouter(tags=["finance"])


@finance_router.get("/finance", response_class=HTMLResponse)
def finance_page():
    """Serve the COD Reconciliation finance page."""
    html_path = STATIC_DIR / "finance.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
