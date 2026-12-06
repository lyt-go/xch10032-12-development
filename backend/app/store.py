"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            # 已存在的运行库不会重建表，这里把新增业务模块补登记进去，
            # 使旧库也能获得「校准器材代管交接 / 演练备料」等新模块的种子数据。
            existing = {name for (name,) in db.execute("SELECT name FROM modules")}
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                    if name not in existing
                ],
            )
            self._migrate_custody_seed(db)

    def _migrate_custody_seed(self, db: sqlite3.Connection) -> None:
        """旧库迁移：补齐代管交接场景引用的校准器材种子行（C6/备用设备/未合格备用件）。

        旧库的 instrument_calib 只有早期 8 条记录，而新模块 calib_handover /
        drill_material 的种子单据引用了新增的 9-11 号校准档案；缺号会让交接窗口
        关联不到校准档。这里按 id 补缺，已存在的记录保持不动。
        """
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", ("instrument_calib",)
        ).fetchone()
        if row is None:
            return
        calibs = json.loads(row[0])
        existing_ids = {item.get("id") for item in calibs}
        missing = [
            item for item in SEED_ROWS.get("instrument_calib", [])
            if item.get("id") not in existing_ids
        ]
        if missing:
            calibs.extend(missing)
            db.execute(
                "UPDATE modules SET records=? WHERE name=?",
                (json.dumps(calibs, ensure_ascii=False), "instrument_calib"),
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}

    # ---- 跨模块查询方法 ----

    def cross_query(self, *modules: str) -> dict[str, list[dict]]:
        """批量加载多个模块的数据，返回 {模块名: [记录, ...]}。

        用于跨模块聚合分析，避免多次独立调用 rows()。
        """
        result: dict[str, list[dict]] = {}
        with closing(self.connect()) as db:
            placeholders = ",".join("?" * len(modules)) if modules else ""
            rows = db.execute(
                f"SELECT name, records FROM modules WHERE name IN ({placeholders})",
                modules,
            ).fetchall()
            loaded = {row[0]: json.loads(row[1]) for row in rows}
        for mod in modules:
            result[mod] = loaded.get(mod, [])
        return result

    def find_by_field(self, module: str, field: str, value: str) -> list[dict]:
        """按字段名和值在指定模块中查找匹配记录。

        >>> store.find_by_field("water_level", "关联测站", "三峡坝前水文站")
        [{"id": 1, "关联测站": "三峡坝前水文站", ...}, ...]
        """
        return [r for r in self.rows(module) if r.get(field) == value]

    def stations_by_basin(self) -> dict[str, list[dict]]:
        """按所在流域对所有测站分组，返回 {流域名: [测站记录, ...]}。"""
        basins: dict[str, list[dict]] = {}
        for st in self.rows("station_register"):
            basin = st.get("所在流域", "未知流域")
            basins.setdefault(basin, []).append(st)
        return basins

    def chain_data(self, chain: str) -> dict[str, list[dict]]:
        """根据链路标识加载关联数据。

        - "hydrology": stations, water_level, flow_rate, rainfall_monitor, flood_warning, report_telegram
        - "water_quality": water_quality, pollution_event, basin_survey
        - "sediment": sediment_test, flow_rate, water_resource, station_register
        - "reservoir": reservoir_oper, water_level, flood_warning, station_register
        - "groundwater": groundwater_level, water_resource, expend_budget
        - "management": instrument_calib, emergency_drill, hydrology_archive, public_service

        返回 dict[str, list[dict]]，每个 key 是模块名，value 是该模块的所有记录。
        """
        chains: dict[str, list[str]] = {
            "hydrology": [
                "station_register", "water_level", "flow_rate",
                "rainfall_monitor", "flood_warning", "report_telegram",
            ],
            "water_quality": ["water_quality", "pollution_event", "basin_survey"],
            "sediment": ["sediment_test", "flow_rate", "water_resource", "station_register"],
            "reservoir": ["reservoir_oper", "water_level", "flood_warning", "station_register"],
            "groundwater": ["groundwater_level", "water_resource", "expend_budget"],
            "management": ["instrument_calib", "emergency_drill", "hydrology_archive", "public_service"],
        }
        modules = chains.get(chain, [])
        return self.cross_query(*modules)


store = Store()
