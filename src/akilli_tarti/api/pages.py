from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from akilli_tarti.api.deps import SESSION_ACCOUNT_KEY

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "web" / "templates")


@dataclass(frozen=True)
class Page:
    path: str
    template: str
    title: str
    in_nav: bool = True
    requires_login: bool = True


PAGES: tuple[Page, ...] = (
    Page("/", "app.html", "Akıllı Tartı", in_nav=False, requires_login=False),
    Page("/panel", "live.html", "Canlı Ölçüm"),
    Page("/panel/profiles", "profiles.html", "Profiller"),
    Page("/panel/history", "history.html", "Geçmiş"),
    Page("/panel/analytics", "analytics.html", "Analiz"),
    Page("/panel/compare", "compare.html", "Karşılaştır"),
    Page("/panel/settings", "settings.html", "Ayarlar"),
    Page("/panel/report", "report.html", "Rapor", in_nav=False),
)


def _register(page: Page) -> None:
    def render(request: Request) -> Response:
        if page.requires_login and not request.session.get(SESSION_ACCOUNT_KEY):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(
            request, page.template, {"page": page, "nav": [p for p in PAGES if p.in_nav]}
        )

    router.add_api_route(page.path, render, methods=["GET"], response_class=HTMLResponse)


for _page in PAGES:
    _register(_page)
