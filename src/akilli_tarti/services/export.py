import csv
import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from akilli_tarti.services.measurement_views import MeasurementView


@dataclass(frozen=True)
class ExportColumn:
    header: str
    width: int
    value: Callable[[MeasurementView], Any]
    number_format: str | None = None


COLUMNS: tuple[ExportColumn, ...] = (
    ExportColumn("Tarih", 18, lambda v: v.measured_at.replace(microsecond=0), "dd.mm.yyyy hh:mm"),
    ExportColumn("Ağırlık (kg)", 13, lambda v: v.weight_kg, "0.00"),
    ExportColumn("Tartı değeri", 16, lambda v: v.original_display),
    ExportColumn("BMI", 8, lambda v: v.bmi, "0.0"),
    ExportColumn("BMI kategori", 14, lambda v: v.bmi_label or ""),
    ExportColumn("Tahmini yağ (%)", 15, lambda v: v.body_fat_percent, "0.0"),
    ExportColumn("Direnç (Ω)", 11, lambda v: v.resistance_ohm),
    ExportColumn("Etiketler", 24, lambda v: ", ".join(v.tags)),
    ExportColumn("Not", 40, lambda v: v.note),
    ExportColumn("Tartı MAC", 19, lambda v: v.scale_mac),
)


def to_csv(views: Sequence[MeasurementView]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(column.header for column in COLUMNS)
    for view in views:
        writer.writerow(_csv_cell(column.value(view)) for column in COLUMNS)
    return buffer.getvalue().encode("utf-8-sig")


def to_xlsx(views: Sequence[MeasurementView], sheet_title: str) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_title[:31]
    sheet.append([column.header for column in COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for view in views:
        sheet.append([_safe_text(column.value(view)) for column in COLUMNS])
    for index, column in enumerate(COLUMNS, start=1):
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = column.width
        if column.number_format:
            for (cell,) in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
                cell.number_format = column.number_format
    sheet.freeze_panes = "A2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _safe_text(value: Any) -> Any:
    """Excel'in serbest metni formül olarak yorumlamasını engeller."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _csv_cell(value: Any) -> Any:
    return "" if value is None else _safe_text(value)
