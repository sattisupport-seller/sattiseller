"""К-38 (владелец 7.12): Excel с iPhone при загрузке давал «Внутренняя ошибка» (TypeError на сервере)."""
import datetime
import io

from openpyxl import Workbook


def _xlsx(rows):
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _upload(client, demo, body):
    return client.post(f"/v1/shops/{demo['shop_id']}/imports", headers=demo["headers"],
                       files={"file": ("затраты.xlsx", body, "application/octet-stream")})


def test_time_and_duration_cells_do_not_break_upload(client, demo):
    body = _xlsx([["Артикул", "Закупка", "Время", "Длительность"],
                  ["908017688", 74000, datetime.time(10, 30), datetime.timedelta(hours=2)]])
    r = _upload(client, demo, body)
    assert r.status_code == 201, r.text
    assert r.json()["sample"][0][:2] == ["908017688", "74000"]


def test_unreadable_xlsx_rows_give_clear_error_not_500(client, demo, monkeypatch):
    from app import imports

    def boom(content, read_only):
        raise TypeError("openpyxl: неожиданный элемент")
    monkeypatch.setattr(imports, "_parse_xlsx_mode", boom)
    r = _upload(client, demo, _xlsx([["Артикул", "Закупка"], ["A1", 1]]))
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "import_bad_file"
