from datetime import date
from enum import StrEnum

from fastapi import APIRouter, Response

from akilli_tarti.api.deps import AccountDep, ContainerDep, DateRangeDep, SessionDep, TagsQuery, require_profile
from akilli_tarti.api.measurements import build_criteria, load_views
from akilli_tarti.services.export import to_csv, to_xlsx

router = APIRouter(prefix="/api/export", tags=["dışa aktarma"])


class ExportFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"


_MEDIA_TYPES = {
    ExportFormat.CSV: "text/csv; charset=utf-8",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@router.get("/{profile_id}.{export_format}")
def export_measurements(
    profile_id: int,
    export_format: ExportFormat,
    session: SessionDep,
    account: AccountDep,
    container: ContainerDep,
    date_range: DateRangeDep,
    tags: TagsQuery,
) -> Response:
    profile = require_profile(session, account.id, profile_id)
    criteria = build_criteria(date_range, tags, profile_id, False)
    views = load_views(session, account.id, criteria, container.calculator)
    content = to_csv(views) if export_format is ExportFormat.CSV else to_xlsx(views, profile.nickname)
    filename = f"olcumler_profil{profile_id}_{date.today():%Y%m%d}.{export_format.value}"
    return Response(
        content=content,
        media_type=_MEDIA_TYPES[export_format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
