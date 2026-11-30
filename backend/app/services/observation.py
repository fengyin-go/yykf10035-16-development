"""气象观测领域服务：观测数据采集、异常检测、封存批次、勘误留痕与复核入口。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ObservationService(BaseModuleService):
    MODULE = "observation"
    ENTITY = "观测记录"
    OPERATION_TERM = "审核记录"
    LIST_FIELDS = ["观测站点", "气温", "气压", "能见度", "风速风向", "云底高度", "观测时间", "备注说明"]
    REQUIRED_FIELDS = ["观测站点", "气温", "气压"]
    STATUS_ORDER = ["草稿", "待审核", "已审核", "已封存"]
    ACTION_RULES = {"审核记录": "已审核", "标注异常": "草稿", "封存归档": "已封存"}
    NEGATIVE_ACTIONS = ["标注异常"]

    def run_action(self, entry_id: int, action: str, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """观测动作：封存归档时落封存批次并固化首版读数，其它动作沿用基类流转。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "封存归档":
            if entry.get("status") == "已封存":
                return None, f"观测记录 {entry_id} 已封存，封存批次不得重复生成"
            entry["status"] = "已封存"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["封存批次"] = self._next_seal_batch(entry.get("观测站点", ""))
            entry["记录编号"] = self._record_code(entry)
            entry["读数版本历史"] = self._bootstrap_versions(entry)
            return entry, f"观测记录已封存，封存批次{entry['封存批次']}"
        if action == "审核记录" and entry.get("status") == "已封存":
            # 已封存记录的复核必须从观测复核导出包入口办理，不允许直接改封存状态。
            return None, "已封存观测记录须从观测复核导出包办理原封存复核，不能直接审核记录"
        return super().run_action(entry_id, action)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is not None:
            entry["记录编号"] = self._record_code(entry)
            entry["读数版本历史"] = []
        return entry, missing

    def correct_reading(
        self,
        entry_id: int,
        field_name: str,
        new_value: str,
        reason: str,
        operator: str = "值班员",
    ) -> tuple[dict[str, Any] | None, str]:
        """对已封存观测记录勘误：追加读数版本，原读数保留在版本历史里，封存状态不动。

        制备中的导出包正是通过版本号漂移发现勘误冲突，保证不会把旧正文配给新校验。
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"观测记录 {entry_id} 不存在"
        if entry.get("status") != "已封存":
            return None, "仅已封存观测记录可以办理勘误，未封存记录可直接修改"
        if field_name not in self.READING_FIELDS:
            return None, f"字段「{field_name}」不属于可勘误读数"
        old_value = str(entry.get(field_name, ""))
        if old_value == str(new_value):
            return None, f"勘误值与原读数一致（{old_value}），无需勘误"
        versions = entry.setdefault("读数版本历史", []) or self._bootstrap_versions(entry)
        version_no = len(versions) + 1
        versions.append({
            "版本号": version_no,
            "字段": field_name,
            "原读数": old_value,
            "更正读数": str(new_value),
            "勘误时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "勘误原因": reason or "观测勘误",
            "经办人": operator,
        })
        entry[field_name] = str(new_value)
        entry["当前读数版本"] = version_no
        return entry, f"读数已勘误：{field_name} {old_value}→{new_value}，原读数保留在版本{version_no - 1}"

    def current_version_no(self, entry: dict[str, Any]) -> int:
        """读取观测记录当前读数版本号；尚未发生勘误时为首版 1。"""
        return int(entry.get("当前读数版本") or 1)

    def reading_snapshot(self, entry: dict[str, Any]) -> dict[str, Any]:
        """导出包快照：记录编号、封存批次与全部读数字段必须来自同一条封存记录。"""
        return {
            "观测记录ID": entry["id"],
            "记录编号": entry.get("记录编号") or self._record_code(entry),
            "观测站点": entry.get("观测站点", ""),
            "封存批次": entry.get("封存批次", ""),
            "观测时间": entry.get("观测时间", ""),
            "读数版本": self.current_version_no(entry),
            "读数": {field: str(entry.get(field, "")) for field in self.READING_FIELDS},
            "版本历史": list(entry.get("读数版本历史", [])),
            "备注说明": entry.get("备注说明", ""),
        }

    def get_sealed_by_station(self, station_code: str) -> list[dict[str, Any]]:
        """按站点取已封存观测，供复核导出包按站点制备（邻站记录不会混入）。"""
        return [
            row for row in store.rows(self.MODULE)
            if row.get("观测站点") == station_code and row.get("status") == "已封存"
        ]

    def get_observations_by_station(self, station_code: str) -> list[dict[str, Any]]:
        """获取指定站点的所有观测记录，供校准、趋势分析使用。"""
        return [
            row for row in store.rows(self.MODULE)
            if row.get("观测站点") == station_code
        ]

    def detect_anomalies(self, entry_id: int) -> dict[str, Any]:
        """对单条观测记录做异常检测：气温超出[-60,60]℃、气压超出[800,1100]hPa、能见度<0。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return {"has_anomaly": False, "reasons": [], "entry_id": entry_id}
        reasons: list[str] = []
        try:
            temp = float(entry.get("气温", 0))
            if temp < -60 or temp > 60:
                reasons.append(f"气温{temp}℃超出合理范围[-60,60]")
        except (ValueError, TypeError):
            reasons.append("气温值无法解析")
        try:
            pressure = float(entry.get("气压", 0))
            if pressure < 800 or pressure > 1100:
                reasons.append(f"气压{pressure}hPa超出合理范围[800,1100]")
        except (ValueError, TypeError):
            reasons.append("气压值无法解析")
        try:
            visibility = float(entry.get("能见度", 0))
            if visibility < 0:
                reasons.append(f"能见度{visibility}为负值")
        except (ValueError, TypeError):
            reasons.append("能见度值无法解析")
        return {
            "has_anomaly": len(reasons) > 0,
            "reasons": reasons,
            "entry_id": entry_id,
        }

    def scan_all_anomalies(self) -> list[dict[str, Any]]:
        """扫描所有观测记录，返回异常清单，供质量评估引用。"""
        results = []
        for row in store.rows(self.MODULE):
            anomaly = self.detect_anomalies(row["id"])
            if anomaly["has_anomaly"]:
                results.append(anomaly)
        return results

    def get_obs_stats_for_station(self, station_code: str) -> dict[str, Any]:
        """计算指定站点的观测统计：平均气温、气压、能见度、记录数，供趋势分析和质量评估。"""
        records = self.get_observations_by_station(station_code)
        temps = []
        pressures = []
        visibilities = []
        for r in records:
            try:
                temps.append(float(r.get("气温", 0)))
            except (ValueError, TypeError):
                pass
            try:
                pressures.append(float(r.get("气压", 0)))
            except (ValueError, TypeError):
                pass
            try:
                visibilities.append(float(r.get("能见度", 0)))
            except (ValueError, TypeError):
                pass
        return {
            "station_code": station_code,
            "record_count": len(records),
            "avg_temp": round(sum(temps) / len(temps), 2) if temps else None,
            "avg_pressure": round(sum(pressures) / len(pressures), 2) if pressures else None,
            "avg_visibility": round(sum(visibilities) / len(visibilities), 2) if visibilities else None,
        }

    def tag_for_calibration(self, station_code: str) -> list[dict[str, Any]]:
        """标记需要校准的观测记录（统计偏离超过阈值），返回建议校准清单。"""
        stats = self.get_obs_stats_for_station(station_code)
        needs_cal = []
        for row in self.get_observations_by_station(station_code):
            try:
                temp = float(row.get("气温", 0))
                if stats.get("avg_temp") and abs(temp - stats["avg_temp"]) > 10:
                    needs_cal.append({"entry_id": row["id"], "station": station_code,
                                       "metric": "气温", "value": temp, "avg": stats["avg_temp"]})
            except (ValueError, TypeError):
                pass
            try:
                pressure = float(row.get("气压", 0))
                if stats.get("avg_pressure") and abs(pressure - stats["avg_pressure"]) > 50:
                    needs_cal.append({"entry_id": row["id"], "station": station_code,
                                       "metric": "气压", "value": pressure, "avg": stats["avg_pressure"]})
            except (ValueError, TypeError):
                pass
        return needs_cal

    READING_FIELDS = ["气温", "气压", "能见度", "风速风向", "云底高度"]

    def _record_code(self, entry: dict[str, Any]) -> str:
        return f"OBS-{int(entry.get('id', 0)):04d}"

    def _next_seal_batch(self, station_code: str) -> str:
        """封存批次按站点+日期+当日序号生成，同一站点每次封存独立成批。"""
        today = datetime.now().strftime("%Y%m%d")
        prefix = f"SEAL-{station_code}-{today}-"
        existing = [
            row.get("封存批次", "") for row in store.rows(self.MODULE)
            if str(row.get("封存批次", "")).startswith(prefix)
        ]
        seq = len(existing) + 1
        return f"{prefix}{seq:02d}"

    def _bootstrap_versions(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """封存时固化首版读数，作为勘误前的原始读数依据。"""
        entry["当前读数版本"] = 1
        return [{
            "版本号": 1,
            "字段": "封存固化",
            "原读数": "",
            "更正读数": str(entry.get("能见度", "")),
            "勘误时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "勘误原因": "封存时固化原始读数",
            "经办人": "封存归档",
        }]
