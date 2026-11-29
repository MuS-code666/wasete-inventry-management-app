import datetime as dt

from bale_planner.db import Repository
from bale_planner.models import Mode, Settings, Shipment, Slot, StockReading, StockTiming
from bale_planner.service import compute, seed_demo

TODAY = dt.date(2026, 11, 16)


def test_defaults_and_settings_roundtrip(tmp_path):
    path = tmp_path / "t.db"
    repo = Repository(path)
    assert [c.name for c in repo.list_carriers()] == ["A社", "B社", "C社"]
    assert repo.get_settings() == Settings()
    repo.save_settings(Settings(storage_cap=150, bales_per_hour=13.5, holiday_work_enabled=False))
    repo.set_mode(Mode.MAX)
    repo.close()

    repo = Repository(path)  # 再起動しても保持される
    st = repo.get_settings()
    assert st.storage_cap == 150 and st.bales_per_hour == 13.5 and st.holiday_work_enabled is False
    assert repo.get_mode() is Mode.MAX
    assert len(repo.list_carriers()) == 3  # 初期データは重複して入らない


def test_carrier_delete_rules(tmp_path):
    import pytest

    path = tmp_path / "t.db"
    repo = Repository(path)
    a, b, c = repo.list_carriers()
    repo.save_shipment(Shipment(TODAY, Slot.AM, a, 1))
    repo.save_shipment(Shipment(TODAY - dt.timedelta(days=1), Slot.AM, b, 1))
    with pytest.raises(ValueError):
        repo.delete_carrier(a.id, TODAY)  # 今日の出荷予定で使用中
    repo.delete_carrier(b.id, TODAY)  # 過去分のみ → 一覧から隠す
    repo.delete_carrier(c.id, TODAY)  # 未使用 → 削除
    assert [x.name for x in repo.list_carriers()] == ["A社"]
    assert [x.name for x in repo.list_carriers(include_deleted=True)] == ["A社", "B社"]
    assert {s.carrier.name for s in repo.list_shipments()} == {"A社", "B社"}
    repo.delete_shipment(repo.list_shipments(TODAY)[0].id)
    repo.delete_carrier(a.id, TODAY)
    repo.close()
    repo = Repository(path)  # 全部削除しても再起動で初期業者が復活しない
    assert repo.list_carriers() == []


def test_old_database_is_migrated(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE carriers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                               standard_load INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
        INSERT INTO carriers(name, standard_load) VALUES ('X社', 30);
    """)
    con.commit()
    con.close()
    repo = Repository(path)
    assert [c.name for c in repo.list_carriers()] == ["X社"]  # 既存の業者を保ち、初期業者を足さない
    backups = list(tmp_path.glob("old.backup-v0.1.0-*.db"))
    assert len(backups) == 1  # 形式を変える前の複製を残す
    con = sqlite3.connect(backups[0])
    assert con.execute("SELECT name FROM carriers").fetchall() == [("X社",)]
    assert "deleted" not in {r[1] for r in con.execute("PRAGMA table_info(carriers)")}
    con.close()
    repo.close()
    repo = Repository(path)  # 2回目以降は複製しない
    assert len(list(tmp_path.glob("old.backup-*"))) == 1
    repo.delete_carrier(repo.list_carriers()[0].id, TODAY)
    assert repo.list_carriers() == []


def test_shipments_crud():
    repo = Repository()
    a = repo.list_carriers()[0]
    s = repo.save_shipment(Shipment(TODAY, Slot.AM, a, 2))
    assert repo.list_shipments()[0].quantity == 88
    s.quantity_override = 80
    repo.save_shipment(s)
    assert repo.list_shipments()[0].quantity == 80
    assert repo.list_shipments(TODAY + dt.timedelta(days=1)) == []
    repo.delete_shipment(s.id)
    assert repo.list_shipments() == []


def test_stock_reading_same_timing_overwrites():
    repo = Repository()
    repo.add_stock_reading(StockReading(TODAY, StockTiming.START, 40))
    repo.add_stock_reading(StockReading(TODAY, StockTiming.START, 42))
    repo.add_stock_reading(StockReading(TODAY, StockTiming.END, 50))
    readings = repo.list_stock_readings()
    assert [(r.timing, r.quantity) for r in readings] == [(StockTiming.END, 50), (StockTiming.START, 42)]


def test_overrides_and_locks():
    repo = Repository()
    repo.set_override(TODAY, "closure")
    repo.set_override(TODAY + dt.timedelta(days=6), "workday")
    ov = repo.get_overrides()
    assert TODAY in ov.closures and TODAY + dt.timedelta(days=6) in ov.workdays
    repo.delete_override(TODAY)
    assert TODAY not in repo.get_overrides().closures
    repo.set_lock(TODAY, Slot.PM, 30)
    repo.set_lock(TODAY, Slot.PM, 20)
    assert [(l.slot, l.bales) for l in repo.list_locks()] == [(Slot.PM, 20)]
    repo.clear_lock(TODAY, Slot.PM)
    assert repo.list_locks() == []


def test_compute_without_stock_returns_none():
    assert compute(Repository(), TODAY) is None


def test_compute_with_demo_and_lock():
    repo = Repository()
    seed_demo(repo, TODAY)
    view = compute(repo, TODAY)
    assert view.start == TODAY and view.stale_days == 0
    assert len(view.visible_days) == 14
    assert not view.plan.errors
    repo.set_lock(TODAY, Slot.AM, 38)
    after = compute(repo, TODAY)
    assert after.plan.day(TODAY).am.production == 38 and after.plan.day(TODAY).am.locked


def test_compute_extends_horizon_when_stock_is_old():
    repo = Repository()
    repo.add_stock_reading(StockReading(TODAY - dt.timedelta(days=3), StockTiming.START, 20))
    view = compute(repo, TODAY)
    assert view.stale_days == 3
    assert len(view.visible_days) == 14
    assert view.visible_days[0].date == TODAY


def test_end_of_day_reading_starts_tomorrow():
    repo = Repository()
    repo.add_stock_reading(StockReading(TODAY, StockTiming.END, 20))
    view = compute(repo, TODAY)
    assert view.start == TODAY + dt.timedelta(days=1)
    assert view.plan.start_inventory == 20
