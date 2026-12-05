"""Local system resource monitor tool backed by `psutil` (SDD §4.5, FR-D03)."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

import psutil

from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)

_BYTES_PER_GB = 1024**3


def _default_disk_path() -> str:
    anchor = Path.home().anchor
    if anchor:
        return anchor
    return os.path.abspath(os.sep)


class GetSystemStatsTool(BaseTool):
    """Non-blocking system health query for CPU, RAM, disk, and battery."""

    name = "get_system_stats"
    description = (
        "查詢目前電腦的 CPU 使用率、記憶體（RAM）佔用、硬碟剩餘空間與電池電量狀態。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.READ_ONLY
    trait_category = "coder"

    def __init__(
        self,
        *,
        disk_path: str | None = None,
        cpu_sample_interval: float = 0.1,
    ) -> None:
        self._disk_path = disk_path or _default_disk_path()
        self._cpu_sample_interval = max(0.0, float(cpu_sample_interval))

    def _collect_stats(self) -> dict[str, Any]:
        cpu_percent = round(float(psutil.cpu_percent(interval=self._cpu_sample_interval)), 1)
        cpu_count = psutil.cpu_count(logical=True) or 1

        vm = psutil.virtual_memory()
        memory_info = {
            "percent": round(float(vm.percent), 1),
            "used_gb": round(vm.used / _BYTES_PER_GB, 2),
            "available_gb": round(vm.available / _BYTES_PER_GB, 2),
            "total_gb": round(vm.total / _BYTES_PER_GB, 2),
        }

        try:
            du = psutil.disk_usage(self._disk_path)
            disk_info: dict[str, Any] = {
                "path": self._disk_path,
                "percent": round(float(du.percent), 1),
                "free_gb": round(du.free / _BYTES_PER_GB, 2),
                "used_gb": round(du.used / _BYTES_PER_GB, 2),
                "total_gb": round(du.total / _BYTES_PER_GB, 2),
            }
        except Exception as exc:
            logger.warning("Failed to read disk usage for %r: %s", self._disk_path, exc)
            disk_info = {"path": self._disk_path, "error": str(exc)}

        battery_info: dict[str, Any]
        try:
            batt = psutil.sensors_battery()
            if batt is None:
                battery_info = {"present": False}
            else:
                secs_left = batt.secsleft
                if secs_left in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
                    minutes_left: int | None = None
                else:
                    minutes_left = max(0, int(secs_left // 60))
                battery_info = {
                    "present": True,
                    "percent": round(float(batt.percent), 1),
                    "power_plugged": bool(batt.power_plugged),
                    "minutes_left": minutes_left,
                }
        except Exception as exc:
            logger.debug("Battery sensor unavailable: %s", exc)
            battery_info = {"present": False}

        return {
            "ok": True,
            "cpu_percent": cpu_percent,
            "cpu_count": cpu_count,
            "memory": memory_info,
            "disk": disk_info,
            "battery": battery_info,
        }

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Collect system metrics on a background thread so UI never blocks."""
        try:
            return await asyncio.to_thread(self._collect_stats)
        except Exception as exc:
            logger.exception("System stats collection failed")
            return {
                "ok": False,
                "error": f"取得系統資源資訊失敗：{exc}",
            }


__all__ = [
    "GetSystemStatsTool",
]
