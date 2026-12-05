"""Whitelisted application, folder, and URL launcher tool (FR-D05 / #2).

Strictly executes ONLY pre-configured aliases from `config.assistant.app_whitelist`.
Never accepts arbitrary paths, commands, or shell execution from the LLM.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse
import webbrowser

from ai_pet.config import AppConfig
from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)

_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
_FORBIDDEN_SHELL_CHARS = ("\n", "\r", "\x00")


def _default_open_url(url: str) -> bool:
    return bool(webbrowser.open(url))


def _default_open_path(target: Path) -> bool:
    if sys.platform == "win32" and hasattr(os, "startfile"):
        os.startfile(str(target))  # type: ignore[attr-defined]
        return True
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(target)], shell=False)
        return True
    subprocess.Popen(["xdg-open", str(target)], shell=False)
    return True


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme.lower() in _ALLOWED_URL_SCHEMES and bool(parsed.netloc)


class LaunchAppTool(BaseTool):
    """Launch a user-whitelisted application, folder, or HTTPS URL by alias only."""

    name = "launch_app"
    description = (
        "開啟使用者於設定白名單（app_whitelist）中預先配置的常用應用程式、資料夾或網址。"
        "支援 action='list' 查詢可用別名，或 action='launch' 搭配 alias 啟動指定項目。"
        "嚴格僅允許白名單內的別名，不接受任意系統路徑或指令。"
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["launch", "list"],
                "description": "操作類型：launch（啟動別名）或 list（列出白名單別名）。預設為 launch。",
            },
            "alias": {
                "type": "string",
                "description": "白名單中的別名（例如 'music'、'docs'），不可傳入任意指令或路徑。",
            },
        },
        "required": [],
    }
    risk_level = ToolRiskLevel.CONFIRM_REQUIRED
    trait_category = "organizer"

    def __init__(
        self,
        config: AppConfig | Callable[[], AppConfig],
        *,
        url_opener: Callable[[str], bool] | None = None,
        path_opener: Callable[[Path], bool] | None = None,
    ) -> None:
        self._config_source = config
        self._url_opener = url_opener if url_opener is not None else _default_open_url
        self._path_opener = path_opener if path_opener is not None else _default_open_path

    def _get_whitelist(self) -> dict[str, str]:
        cfg = self._config_source() if callable(self._config_source) else self._config_source
        raw = getattr(cfg.assistant, "app_whitelist", None) or {}
        return {
            str(k).strip(): str(v).strip()
            for k, v in raw.items()
            if str(k).strip() and str(v).strip()
        }

    def _lookup_alias(self, alias: str) -> tuple[str | None, str | None, list[str]]:
        whitelist = self._get_whitelist()
        available = sorted(whitelist.keys())
        cleaned = alias.strip()
        if not cleaned:
            return None, None, available
        if cleaned in whitelist:
            return cleaned, whitelist[cleaned], available
        lowered = cleaned.casefold()
        for key, target in whitelist.items():
            if key.casefold() == lowered:
                return key, target, available
        return None, None, available

    async def execute(
        self,
        action: str = "launch",
        alias: str = "",
        **_kwargs: Any,
    ) -> dict[str, Any]:
        op = (action or "launch").strip().lower()
        whitelist = self._get_whitelist()
        available = sorted(whitelist.keys())

        if op == "list":
            return {
                "ok": True,
                "action": "list",
                "aliases": available,
                "count": len(available),
            }

        if op != "launch":
            return {
                "ok": False,
                "error": f"不支援的操作 '{action}'，僅支援 'launch' 或 'list'。",
            }

        if not available:
            return {
                "ok": False,
                "error": "目前白名單（app_whitelist）為空，請先在設定視窗或 config.yaml 新增允許啟動的項目。",
                "aliases": [],
            }

        matched_alias, target, _ = self._lookup_alias(alias)
        if matched_alias is None or target is None:
            return {
                "ok": False,
                "error": f"別名 '{alias}' 不在白名單內，已拒絕啟動。",
                "aliases": available,
            }

        if any(ch in target for ch in _FORBIDDEN_SHELL_CHARS):
            return {
                "ok": False,
                "error": f"白名單項目 '{matched_alias}' 含有無效控制字元，已拒絕啟動。",
            }

        if _is_http_url(target):
            try:
                opened = bool(self._url_opener(target))
            except Exception as exc:
                logger.warning("Failed opening whitelisted URL %r", matched_alias, exc_info=True)
                return {"ok": False, "alias": matched_alias, "error": f"開啟網址失敗：{exc}"}
            return {
                "ok": opened,
                "action": "launch",
                "alias": matched_alias,
                "target_type": "url",
                "target": target,
            }

        # Reject non-http(s) URI schemes such as javascript:, file:, ms-msdt:, etc.
        parsed = urlparse(target)
        if parsed.scheme and len(parsed.scheme) > 1:
            return {
                "ok": False,
                "alias": matched_alias,
                "error": f"不允許的網址協定 '{parsed.scheme}:'，僅支援 http/https 或本機既有路徑。",
            }

        resolved_path = Path(target).expanduser()
        if not resolved_path.exists():
            return {
                "ok": False,
                "alias": matched_alias,
                "error": f"白名單路徑不存在：{resolved_path}",
            }

        try:
            opened = bool(self._path_opener(resolved_path))
        except Exception as exc:
            logger.warning("Failed launching whitelisted path %r", matched_alias, exc_info=True)
            return {"ok": False, "alias": matched_alias, "error": f"啟動目標失敗：{exc}"}

        return {
            "ok": opened,
            "action": "launch",
            "alias": matched_alias,
            "target_type": "directory" if resolved_path.is_dir() else "file",
            "target": str(resolved_path),
        }


__all__ = ["LaunchAppTool"]
