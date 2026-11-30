"""观测复核导出包领域服务：封存观测复核材料的申请、封装、验包与复核闭环。

业务约束：
- 导出包只含所选站点、封存批次和具体观测，邻站同时刻记录不得混入；
- 包内正文、记录编号与读数校验必须对应同一批次，封装时再次核对，版本漂移即冲突；
- 并发导出与勘误只交付完整一版：制备中发生勘误的包一律作废，须重新申请；
- 已下载材料按记录编号长期可查证，观测被勘误后原读数仍保留在包快照与版本历史中；
- 复核完成后情报归档结清待复核凭据，旧封存版本保持封存不动。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.observation import ObservationService
from app.store import store


class ReviewPackageService(BaseModuleService):
    MODULE = "review_package"
    ENTITY = "观测复核导出包"
    OPERATION_TERM = "提交复核结果"
    LIST_FIELDS = [
        "包编号", "站点代码", "封存批次", "观测记录编号", "封装版本", "申请人员",
        "申请时间", "包状态", "复核人", "待办事项", "备注说明",
    ]
    REQUIRED_FIELDS = ["站点代码", "封存批次", "观测记录编号"]
    STATUS_ORDER = ["制备中", "封装冲突", "待下载", "已下载", "待复核", "已结清"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ---- 档案员：申请取包（制备） -------------------------------------------------

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """导出包只能经申请取包流程产生，拒绝通用登记，避免出现缺快照的残缺包。"""
        return None, ["复核导出包不支持通用登记，请使用「申请取包」按站点/封存批次/观测制备"]

    def apply_package(
        self,
        station_code: str,
        seal_batch: str,
        observation_ids: list[int],
        applicant: str = "档案员",
    ) -> tuple[dict[str, Any] | None, str]:
        """申请制备复核导出包：锁定站点、封存批次和具体观测，初始处于制备中。"""
        obs_svc: ObservationService = store_service("observation")
        if not observation_ids:
            return None, "导出包至少要选择一条具体观测记录"
        sealed = obs_svc.get_sealed_by_station(station_code)
        by_id = {int(row["id"]): row for row in sealed}
        missing = [oid for oid in observation_ids if int(oid) not in by_id]
        if missing:
            return None, (
                f"观测记录 {missing} 不属于站点 {station_code} 的封存批次，"
                "邻站或未封存记录不得混入导出包"
            )
        wrong_batch = [
            oid for oid in observation_ids
            if by_id[int(oid)].get("封存批次") != seal_batch
        ]
        if wrong_batch:
            return None, (
                f"观测记录 {wrong_batch} 不属于封存批次 {seal_batch}，"
                "导出包正文与批次必须对应"
            )
        rows = store.rows(self.MODULE)
        package = {
            "id": self._next_id(),
            "包编号": self._next_package_code(),
            "站点代码": station_code,
            "封存批次": seal_batch,
            "观测记录编号": ",".join(by_id[int(oid)].get("记录编号", f"OBS-{int(oid):04d}")
                                     for oid in observation_ids),
            "观测记录ID": list(observation_ids),
            # 申请取包瞬间锁定每条观测的读数版本；制备期间发生勘误将在封装时检出冲突。
            "锁定版本": {
                int(oid): obs_svc.current_version_no(by_id[int(oid)])
                for oid in observation_ids
            },
            "封装版本": "",
            "申请人员": applicant,
            "申请时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "包状态": "制备中",
            "复核人": "",
            "待办事项": "等待封装验包",
            "冲突说明": "",
            "快照": None,
            "校验信息": None,
            "复核登记": None,
            "复核回执": None,
            "归档凭据ID": None,
            "下载时间": "",
            "备注说明": f"档案员申请取包:站点{station_code}/批次{seal_batch}",
            "status": "制备中",
            "pending": True,
            "abnormal": False,
        }
        rows.append(package)
        return package, f"导出包 {package['包编号']} 已进入制备中，等待封装"

    # ---- 封装：勘误冲突检测 + 同批次完整性校验 ------------------------------------

    def finalize_package(self, package_id: int) -> tuple[dict[str, Any] | None, str]:
        """封装导出包：制备期间发生勘误（版本漂移）即判冲突，交付完整一版或作废。"""
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"导出包 {package_id} 不存在"
        if package["包状态"] != "制备中":
            return None, f"导出包当前为「{package['包状态']}」，仅制备中的包可以封装"
        obs_svc: ObservationService = store_service("observation")
        conflicts: list[dict[str, Any]] = []
        snapshots: list[dict[str, Any]] = []
        locked_versions = package.get("锁定版本") or {}
        for oid in package["观测记录ID"]:
            entry = store.find("observation", int(oid))
            if entry is None or entry.get("观测站点") != package["站点代码"]:
                conflicts.append({"观测记录ID": oid, "原因": "记录缺失或站点不一致"})
                continue
            if entry.get("封存批次") != package["封存批次"]:
                conflicts.append({"观测记录ID": oid, "原因": "封存批次不匹配"})
                continue
            # 申请制备后若发生过勘误，当前读数版本会高于申请时锁定的版本。
            locked_no = locked_versions.get(int(oid))
            current_no = obs_svc.current_version_no(entry)
            if current_no != locked_no:
                conflicts.append({
                    "观测记录ID": oid,
                    "记录编号": entry.get("记录编号"),
                    "原因": (
                        f"制备期间读数被勘误：申请时版本{locked_no}，"
                        f"当前版本{current_no}"
                    ),
                })
                continue
            snapshots.append(obs_svc.reading_snapshot(entry))
        if conflicts:
            package["包状态"] = "封装冲突"
            package["status"] = "封装冲突"
            package["pending"] = True
            package["abnormal"] = True
            package["冲突说明"] = json.dumps(conflicts, ensure_ascii=False)
            package["待办事项"] = "封装冲突已作废，请重新申请取包"
            return package, (
                "封装冲突：制备期间观测读数被勘误，为避免旧正文配新校验，"
                f"该包作废（{len(conflicts)}条冲突），请重新申请导出包"
            )
        # 完整一版：快照与校验信息同时落包，二者同批次、同记录编号。
        checksum = self._build_checksum(package, snapshots)
        package["快照"] = snapshots
        package["校验信息"] = {
            "包编号": package["包编号"],
            "站点代码": package["站点代码"],
            "封存批次": package["封存批次"],
            "记录校验": [
                {
                    "记录编号": snap["记录编号"],
                    "读数版本": snap["读数版本"],
                    "读数校验码": self._record_checksum(snap),
                }
                for snap in snapshots
            ],
            "整包校验码": checksum,
            "封装时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        package["封装版本"] = "、".join(
            f"{snap['记录编号']}@V{snap['读数版本']}" for snap in snapshots
        )
        package["包状态"] = "待下载"
        package["status"] = "待下载"
        package["待办事项"] = "封装完成，等待档案员验包下载"
        package["冲突说明"] = ""
        return package, f"导出包 {package['包编号']} 封装完成，快照与校验信息同批次锁定"

    # ---- 档案员：验包下载，归档登记待复核凭据 -------------------------------------

    def verify_and_download(self, package_id: int) -> tuple[dict[str, Any] | None, str]:
        """验包后下载：重算整包/记录校验码，通过后情报归档登记待复核凭据。"""
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"导出包 {package_id} 不存在"
        if package["包状态"] != "待下载":
            return None, f"导出包当前为「{package['包状态']}」，仅待下载的包可以验包下载"
        ok, message = self.verify_checksum(package)
        if not ok:
            return None, f"验包失败：{message}"
        package["包状态"] = "已下载"
        package["status"] = "已下载"
        package["下载时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        package["待办事项"] = "材料已交付，等待气象观测办理原封存复核"
        credential_id = self._register_archive_credential(package)
        package["归档凭据ID"] = credential_id
        return package, (
            f"验包通过（整包校验码{package['校验信息']['整包校验码'][:12]}…），"
            f"材料已下载，情报归档已登记待复核凭据#{credential_id}"
        )

    def verify_checksum(self, package: dict[str, Any]) -> tuple[bool, str]:
        """重算快照校验码并与包内校验信息比对，确认材料未被串改或混版。"""
        snapshots = package.get("快照")
        checksum_info = package.get("校验信息")
        if not snapshots or not checksum_info:
            return False, "包内缺少快照或校验信息"
        if self._build_checksum(package, snapshots) != checksum_info.get("整包校验码"):
            return False, "整包校验码不一致，材料版本不完整"
        stored = {item["记录编号"]: item for item in checksum_info.get("记录校验", [])}
        for snap in snapshots:
            item = stored.get(snap["记录编号"])
            if item is None:
                return False, f"记录 {snap['记录编号']} 缺少对应校验信息"
            if item.get("读数版本") != snap["读数版本"]:
                return False, f"记录 {snap['记录编号']} 正文与校验版本不一致"
            if item.get("读数校验码") != self._record_checksum(snap):
                return False, f"记录 {snap['记录编号']} 读数校验码不一致"
            if snap["观测站点"] != package["站点代码"] or snap["封存批次"] != package["封存批次"]:
                return False, f"记录 {snap['记录编号']} 站点或批次与包不一致"
        return True, "校验通过"

    # ---- 值班员：气象观测从导出包办理原封存复核 -----------------------------------

    def open_review(
        self,
        package_id: int,
        station_code: str,
        reviewer: str,
        todo: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """气象观测复核入口：验包并核对站点适用性后，登记读数版本、复核人和待办。"""
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"导出包 {package_id} 不存在"
        if package["包状态"] not in ("已下载", "待复核"):
            return None, (
                f"导出包当前为「{package['包状态']}」，"
                "只有已下载的复核材料才能办理原封存复核"
            )
        if package["站点代码"] != station_code:
            return None, (
                f"导出包 {package['包编号']} 属于站点 {package['站点代码']}，"
                f"不适用于站点 {station_code} 的复核，无法办理"
            )
        ok, message = self.verify_checksum(package)
        if not ok:
            return None, f"验包失败：{message}"
        package["包状态"] = "待复核"
        package["status"] = "待复核"
        package["复核人"] = reviewer
        package["待办事项"] = todo or "复核待提交结果"
        package["复核登记"] = {
            "登记时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "复核人": reviewer,
            "读数版本": list(package["校验信息"]["记录校验"]),
            "待办": package["待办事项"],
        }
        return package, (
            f"复核已受理：{package['包编号']}，"
            f"锁定读数版本 {package['封装版本']}，复核人 {reviewer}"
        )

    def submit_review(
        self,
        package_id: int,
        result: str,
        reviewer: str | None = None,
        conclusion: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """复查完成提交复核结果：同步写气象观测与情报归档两处审核回执并结清凭据。"""
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"导出包 {package_id} 不存在"
        if package["包状态"] != "待复核":
            return None, f"导出包当前为「{package['包状态']}」，请先办理复核登记再提交结果"
        reviewer = reviewer or package.get("复核人") or "值班员"
        receipt_no = f"REV-{datetime.now().strftime('%Y%m%d%H%M%S')}-{package_id:03d}"
        receipt = {
            "回执编号": receipt_no,
            "包编号": package["包编号"],
            "站点代码": package["站点代码"],
            "封存批次": package["封存批次"],
            "复核结论": result,
            "复核说明": conclusion,
            "复核人": reviewer,
            "读数版本": package["封装版本"],
            "审核时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        package["复核回执"] = receipt
        package["pending"] = False
        package["待办事项"] = "复核结果已提交，归档凭据待结清"
        # 气象观测侧：在每条封存观测上登记同一审核回执，封存状态与读数保持不动。
        for oid in package["观测记录ID"]:
            entry = store.find("observation", int(oid))
            if entry is not None:
                entry.setdefault("复核回执", []).append(dict(receipt))
        # 情报归档侧：结清该包的待复核凭据，旧版本仍保持封存。
        credential = (
            store.find("archive_credential", int(package["归档凭据ID"]))
            if package.get("归档凭据ID") else None
        )
        if credential is not None:
            credential["凭据状态"] = "已结清"
            credential["status"] = "已结清"
            credential["pending"] = False
            credential["结清时间"] = receipt["审核时间"]
            credential["审核回执"] = dict(receipt)
        package["包状态"] = "已结清"
        package["status"] = "已结清"
        package["待办事项"] = "归档待复核凭据已结清，旧封存版本保持封存"
        return package, (
            f"复核结果「{result}」已提交，审核回执 {receipt_no} 已同步到气象观测与情报归档，"
            "待复核凭据结清"
        )

    # ---- 查询辅助 ----------------------------------------------------------------

    def get_package_detail(self, package_id: int) -> dict[str, Any] | None:
        """按包编号/ID查证已下载材料，勘误后仍可凭快照核对原读数。"""
        package = store.find(self.MODULE, package_id)
        return package

    def list_credentials(self, station_code: str | None = None) -> list[dict[str, Any]]:
        """情报归档视角：列出各导出包的待复核凭据及结清状态。"""
        rows = store.rows("archive_credential")
        if station_code:
            rows = [row for row in rows if row.get("站点代码") == station_code]
        return rows

    def pending_credential_count(self) -> int:
        return sum(
            1 for row in store.rows("archive_credential")
            if row.get("凭据状态") == "待复核"
        )

    # ---- 内部工具 ----------------------------------------------------------------

    def _register_archive_credential(self, package: dict[str, Any]) -> int:
        rows = store.rows("archive_credential")
        credential_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        rows.append({
            "id": credential_id,
            "凭据编号": f"ARC-REV-{package['包编号']}",
            "站点代码": package["站点代码"],
            "封存批次": package["封存批次"],
            "来源包编号": package["包编号"],
            "观测记录编号": package["观测记录编号"],
            "读数版本": package["封装版本"],
            "凭据状态": "待复核",
            "登记时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "结清时间": "",
            "审核回执": None,
            "备注说明": "验包下载后登记的待复核凭据",
            "status": "待复核",
            "pending": True,
            "abnormal": False,
        })
        return credential_id

    def _next_id(self) -> int:
        return max((int(row.get("id", 0)) for row in store.rows(self.MODULE)), default=0) + 1

    def _next_package_code(self) -> str:
        seq = len(store.rows(self.MODULE)) + 1
        return f"RP-{datetime.now().strftime('%Y%m%d')}-{seq:04d}"

    def _record_checksum(self, snapshot: dict[str, Any]) -> str:
        """单条记录读数校验码：记录编号+批次+读数版本+全部读数字段联合哈希。"""
        payload = json.dumps({
            "记录编号": snapshot["记录编号"],
            "封存批次": snapshot["封存批次"],
            "读数版本": snapshot["读数版本"],
            "读数": snapshot["读数"],
        }, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _build_checksum(self, package: dict[str, Any], snapshots: list[dict[str, Any]]) -> str:
        payload = json.dumps({
            "包编号": package["包编号"],
            "站点代码": package["站点代码"],
            "封存批次": package["封存批次"],
            "记录校验码": [self._record_checksum(snap) for snap in snapshots],
        }, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def store_service(module: str) -> Any:
    """延迟导入服务注册表，避免循环导入。"""
    from app.services import SERVICES
    return SERVICES[module]
