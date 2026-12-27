"""Standard MCP-compatible read-only tool gateway with parallel execution and audit traces."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import math
import re
import time
from typing import Annotated, Any, Literal
from urllib.parse import quote
import uuid

import httpx
from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from .models import Identifier, StrictModel
from .restaurant_search import (
    AmapRestaurantSearch,
    BASE_URL as AMAP_BASE_URL,
    RestaurantQuery,
    RestaurantSearchError,
    clean,
    coordinates,
    positive_number,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


CITY_ADCODES: dict[str, str] = {
    "北京": "110000", "上海": "310000", "天津": "120000", "重庆": "500000",
    "杭州": "330100", "苏州": "320500", "南京": "320100", "宁波": "330200",
    "无锡": "320200", "深圳": "440300", "广州": "440100", "成都": "510100",
    "武汉": "420100", "西安": "610100", "长沙": "430100", "厦门": "350200",
    "青岛": "370200", "合肥": "340100", "郑州": "410100", "济南": "370100",
}

_ADVERSE_WEATHER_RE = re.compile(r"雨|雪|暴|雷|台风|冰雹|大风|扬沙|沙尘|重度霾")
_SAFE_SERVICE_RE = re.compile(r"^[A-Za-z0-9-]{2,12}$")
_ALLOWED_SCHEMES = ("androidamap://", "iosamap://", "https://", "geo:", "content://")

_MOCK_WEATHER: dict[str, dict[str, Any]] = {
    "杭州": {"weather": "中雨转大雨", "temperature_c": 14, "wind": "东北风 3级", "is_adverse": True,
            "adverse_reason": "降雨较强，户外景区与滨水游览可能受阻"},
    "上海": {"weather": "多云转阴", "temperature_c": 18, "wind": "东南风 2级", "is_adverse": False,
            "adverse_reason": None},
    "苏州": {"weather": "小雨", "temperature_c": 15, "wind": "东风 3级", "is_adverse": True,
            "adverse_reason": "间歇小雨，建议准备雨具或室内备选"},
    "北京": {"weather": "晴", "temperature_c": 11, "wind": "北风 3级", "is_adverse": False,
            "adverse_reason": None},
    "武汉": {"weather": "晴间多云", "temperature_c": 17, "wind": "南风 2级", "is_adverse": False,
            "adverse_reason": None},
    "深圳": {"weather": "多云", "temperature_c": 24, "wind": "微风 2级", "is_adverse": False,
            "adverse_reason": None},
}

_MOCK_POIS: dict[tuple[str, str], list[dict[str, Any]]] = {
    ("杭州", "indoor_backup"): [
        {"id": "hz_in_1", "name": "浙江省博物馆之江馆区", "address": "西湖区文景路之江文化中心",
         "category": "博物馆·室内", "walk_seconds": 480, "cost_yuan": None, "rating": 4.9, "location": "120.098500,30.149200"},
        {"id": "hz_in_2", "name": "中国丝绸博物馆", "address": "西湖区玉皇山路73-1号",
         "category": "博物馆·室内", "walk_seconds": 660, "cost_yuan": None, "rating": 4.8, "location": "120.148600,30.223800"},
        {"id": "hz_in_3", "name": "湖滨银泰 in77 室内连廊茶室", "address": "上城区延安路258号",
         "category": "室内商业/茶歇", "walk_seconds": 360, "cost_yuan": 78.0, "rating": 4.7, "location": "120.163600,30.256400"},
    ],
    ("杭州", "hotel"): [
        {"id": "hz_ht_1", "name": "杭州西湖国宾馆", "address": "西湖区杨公堤18号",
         "category": "五星级酒店", "walk_seconds": 420, "cost_yuan": 1280.0, "rating": 4.9, "location": "120.130400,30.236900"},
        {"id": "hz_ht_2", "name": "杭州东站全季精选酒店", "address": "上城区新风路288号",
         "category": "舒适型酒店", "walk_seconds": 300, "cost_yuan": 420.0, "rating": 4.7, "location": "120.212400,30.291200"},
    ],
    ("杭州", "dining"): [
        {"id": "hz_dn_1", "name": "知味观·味庄（杨公堤店）", "address": "西湖区杨公堤10-12号",
         "category": "杭帮菜·清淡", "walk_seconds": 480, "cost_yuan": 128.0, "rating": 4.8, "location": "120.132100,30.238900"},
        {"id": "hz_dn_2", "name": "新白鹿餐厅（湖滨银泰店）", "address": "上城区延安路258号",
         "category": "杭帮家常菜", "walk_seconds": 360, "cost_yuan": 76.0, "rating": 4.6, "location": "120.163800,30.256600"},
    ],
    ("苏州", "indoor_backup"): [
        {"id": "sz_in_1", "name": "苏州博物馆本馆（室内展厅）", "address": "姑苏区东北街204号",
         "category": "博物馆·室内", "walk_seconds": 420, "cost_yuan": None, "rating": 4.9, "location": "120.628300,31.323500"},
        {"id": "sz_in_2", "name": "诚品生活苏州室内书店", "address": "工业园区月廊街8号",
         "category": "人文书店·室内", "walk_seconds": 540, "cost_yuan": 65.0, "rating": 4.8, "location": "120.713600,31.320400"},
    ],
    ("上海", "indoor_backup"): [
        {"id": "sh_in_1", "name": "西岸美术馆（蓬皮杜特展）", "address": "徐汇区龙腾大道2600号",
         "category": "美术馆·室内", "walk_seconds": 480, "cost_yuan": 120.0, "rating": 4.8, "location": "121.459600,31.178200"},
        {"id": "sh_in_2", "name": "上海博物馆东馆", "address": "浦东新区世纪大道1952号",
         "category": "博物馆·室内", "walk_seconds": 540, "cost_yuan": None, "rating": 4.9, "location": "121.544400,31.224800"},
    ],
    ("上海", "dining"): [
        {"id": "sh_dn_1", "name": "老正兴菜馆（福州路总店）", "address": "黄浦区福州路556号",
         "category": "本帮菜", "walk_seconds": 420, "cost_yuan": 135.0, "rating": 4.7, "location": "121.481000,31.233500"},
    ],
}


class WeatherInput(StrictModel):
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    extensions: Literal["base", "all"] = "all"


class PoiSearchInput(StrictModel):
    category: Literal["dining", "hotel", "indoor_backup", "scenic"] = "dining"
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    near: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)] | None = None
    max_walk_minutes: int | None = Field(default=None, ge=1, le=60)
    max_cost_yuan: int | None = Field(default=None, ge=1, le=100000)
    prefer_mild: bool = False
    limit: int = Field(default=3, ge=1, le=6)


class WalkingEtaInput(StrictModel):
    origin: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    destination: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] = ""


class CalendarEventSpec(StrictModel):
    uid: Identifier
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    start: AwareDatetime
    end: AwareDatetime
    location: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("Calendar event end must be after start")
        return self


class CalendarExportInput(StrictModel):
    events: list[CalendarEventSpec] = Field(min_length=1, max_length=20)
    calendar_name: str = Field(default="ScreenMind 行程", min_length=1, max_length=80)


class DeepLinkInput(StrictModel):
    kind: Literal["amap_nav", "calendar_insert", "rail_lookup", "flight_lookup"]
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    target_id: Identifier | None = None
    destination_name: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=30)
    lng: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    service_no: str | None = Field(default=None, max_length=16)
    start_iso: str | None = Field(default=None, max_length=40)
    end_iso: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=120)


def _city_base(city: str) -> str:
    return city.strip().removesuffix("市")


def _ics_escape(value: str) -> str:
    return (value.replace("\\", "\\\\").replace("\r", "")
            .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))


def _fold_ics(lines: list[str]) -> str:
    folded = []
    for line in lines:
        current = ""
        for char in line:
            if len((current + char).encode("utf-8")) > 75:
                folded.append(current)
                current = " "
            current += char
        folded.append(current)
    return "\r\n".join(folded) + "\r\n"


def _haversine_meters(c1: str, c2: str) -> int:
    lon1, lat1 = map(float, c1.split(","))
    lon2, lat2 = map(float, c2.split(","))
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(round(2 * r * math.asin(min(1.0, math.sqrt(a)))))


def _safe_uri(uri: str) -> str:
    if not uri:
        return ""
    if not uri.startswith(_ALLOWED_SCHEMES):
        raise ValueError("Unsafe deep link URI scheme")
    if any(ch in uri for ch in ("\r", "\n", "\x00")):
        raise ValueError("Unsafe control characters in URI")
    return uri


def _sanitize_args(arguments: dict[str, Any]) -> dict[str, Any]:
    sanitized = {}
    for k, v in arguments.items():
        if "key" in k.lower() or "token" in k.lower() or "secret" in k.lower():
            continue
        sanitized[k] = v
    return sanitized


class MCPToolGateway:
    """MCP-style tool registry with schema discovery, parallel async batching, and audit traces."""

    def __init__(self, amap_web_key: str = "", *, transport=None, timeout: float = 4.5, max_traces: int = 120):
        self.amap_web_key = (amap_web_key or "").strip()
        self.transport = transport
        self.timeout = timeout
        self.max_traces = max_traces
        self.traces: list[dict[str, Any]] = []
        self._restaurant_search = (
            (AmapRestaurantSearch(self.amap_web_key, transport=transport) if transport is not None
             else AmapRestaurantSearch(self.amap_web_key))
            if self.amap_web_key else None
        )
        self._registry: dict[str, dict[str, Any]] = {
            "amap.weather": {
                "name": "amap.weather",
                "description": "查询指定城市的实时与未来天气，自动识别降雨/台风/降温等户外预警信号。",
                "inputSchema": WeatherInput.model_json_schema(),
                "model": WeatherInput,
                "handler": self._weather,
            },
            "amap.search_poi": {
                "name": "amap.search_poi",
                "description": "检索餐饮、酒店、室内雨天备选（博物馆/美术馆/商业连廊）或景区 POI。",
                "inputSchema": PoiSearchInput.model_json_schema(),
                "model": PoiSearchInput,
                "handler": self._search_poi,
            },
            "amap.walking_eta": {
                "name": "amap.walking_eta",
                "description": "估算起点到终点的步行距离（米）与步行耗时（秒/分钟）。",
                "inputSchema": WalkingEtaInput.model_json_schema(),
                "model": WalkingEtaInput,
                "handler": self._walking_eta,
            },
            "calendar.export_ics": {
                "name": "calendar.export_ics",
                "description": "将一项或多项已核验的行程/日程生成标准 RFC 5545 ICS 日历文本与 SHA-256 校验摘要。",
                "inputSchema": CalendarExportInput.model_json_schema(),
                "model": CalendarExportInput,
                "handler": self._export_ics,
            },
            "deeplink.build": {
                "name": "deeplink.build",
                "description": "构造安全校验后的高德导航、系统日历写入、12306 列车或航班动态 DeepLink。",
                "inputSchema": DeepLinkInput.model_json_schema(),
                "model": DeepLinkInput,
                "handler": self._build_deeplink,
            },
        }

    @property
    def mode(self) -> str:
        return "live" if self.amap_web_key else "fallback"

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {"name": spec["name"], "description": spec["description"], "inputSchema": spec["inputSchema"]}
            for spec in self._registry.values()
        ]

    def openai_tools(self, names: list[str] | tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        selected = names if names is not None else list(self._registry)
        tools = []
        for name in selected:
            spec = self._registry.get(name)
            if not spec:
                continue
            tools.append({
                "type": "function",
                "function": {
                    "name": name.replace(".", "_"),
                    "description": spec["description"],
                    "parameters": spec["inputSchema"],
                },
            })
        return tools

    def resolve_tool_name(self, name: str) -> str | None:
        if name in self._registry:
            return name
        dotted = name.replace("_", ".", 1)
        return dotted if dotted in self._registry else None

    def _record_trace(self, trace: dict[str, Any]) -> dict[str, Any]:
        self.traces.append(trace)
        if len(self.traces) > self.max_traces:
            del self.traces[: len(self.traces) - self.max_traces]
        return trace

    async def execute(self, tool_name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        resolved = self.resolve_tool_name(tool_name)
        call_id = "mcp_" + uuid.uuid4().hex[:12]
        started = time.monotonic()
        clean_args = _sanitize_args(arguments or {})
        if not resolved:
            trace = self._record_trace({
                "call_id": call_id, "tool": str(tool_name)[:80], "arguments": clean_args,
                "status": "error", "source": "local", "duration_ms": 0,
                "summary": f"未注册的 MCP 工具: {tool_name}", "error": "unknown_tool", "at": _utc_now(),
            })
            return {"error": f"Unknown MCP tool: {tool_name}"}, trace
        spec = self._registry[resolved]
        try:
            validated = spec["model"].model_validate(arguments or {})
            result, source, summary = await spec["handler"](validated)
            status = "fallback" if source == "mock_fallback" else "ok"
            duration_ms = max(0, round((time.monotonic() - started) * 1000))
            trace = self._record_trace({
                "call_id": call_id, "tool": resolved, "arguments": clean_args,
                "status": status, "source": source, "duration_ms": duration_ms,
                "summary": summary, "error": None, "at": _utc_now(),
            })
            return result, trace
        except Exception as exc:
            duration_ms = max(0, round((time.monotonic() - started) * 1000))
            trace = self._record_trace({
                "call_id": call_id, "tool": resolved, "arguments": clean_args,
                "status": "error", "source": "local", "duration_ms": duration_ms,
                "summary": f"{resolved} 调用失败 ({type(exc).__name__})",
                "error": str(exc)[:200], "at": _utc_now(),
            })
            return {"error": str(exc)[:200]}, trace

    async def execute_batch(self, calls: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """Run independent MCP tool calls concurrently via asyncio.gather."""
        if not calls:
            return []
        tasks = [self.execute(call.get("tool", ""), call.get("arguments") or {}) for call in calls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        normalized: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for call, outcome in zip(calls, results):
            if isinstance(outcome, Exception):
                trace = self._record_trace({
                    "call_id": "mcp_" + uuid.uuid4().hex[:12],
                    "tool": str(call.get("tool", ""))[:80],
                    "arguments": _sanitize_args(call.get("arguments") or {}),
                    "status": "error", "source": "local", "duration_ms": 0,
                    "summary": f"并行执行异常 ({type(outcome).__name__})",
                    "error": str(outcome)[:200], "at": _utc_now(),
                })
                normalized.append(({"error": str(outcome)[:200]}, trace))
            else:
                normalized.append(outcome)
        return normalized

    async def _amap_get(self, path: str, **params) -> dict[str, Any]:
        async with httpx.AsyncClient(transport=self.transport, trust_env=False) as client:
            async with asyncio.timeout(self.timeout):
                resp = await client.get(AMAP_BASE_URL + path, params={"key": self.amap_web_key, **params})
                resp.raise_for_status()
                data = resp.json()
        if not isinstance(data, dict) or str(data.get("status")) != "1":
            raise RestaurantSearchError("AMap request unsuccessful")
        return data

    async def _weather(self, req: WeatherInput) -> tuple[dict[str, Any], str, str]:
        city = _city_base(req.city)
        if self.amap_web_key:
            try:
                query_city = CITY_ADCODES.get(city, city)
                data = await self._amap_get("/v3/weather/weatherInfo", city=query_city, extensions=req.extensions)
                forecasts_raw = data.get("forecasts") or []
                lives_raw = data.get("lives") or []
                forecasts = []
                weather_text = ""
                temp_c: int | None = None
                wind = ""
                if forecasts_raw and isinstance(forecasts_raw[0], dict):
                    casts = forecasts_raw[0].get("casts") or []
                    for cast in casts[:4]:
                        day_w = str(cast.get("dayweather") or "")
                        night_w = str(cast.get("nightweather") or "")
                        forecasts.append({
                            "date": cast.get("date"),
                            "day_weather": day_w,
                            "night_weather": night_w,
                            "day_temp_c": int(cast["daytemp"]) if str(cast.get("daytemp", "")).lstrip("-").isdigit() else None,
                            "night_temp_c": int(cast["nighttemp"]) if str(cast.get("nighttemp", "")).lstrip("-").isdigit() else None,
                        })
                    if forecasts:
                        weather_text = forecasts[0]["day_weather"]
                        temp_c = forecasts[0]["day_temp_c"]
                elif lives_raw and isinstance(lives_raw[0], dict):
                    live = lives_raw[0]
                    weather_text = str(live.get("weather") or "")
                    if str(live.get("temperature", "")).lstrip("-").isdigit():
                        temp_c = int(live["temperature"])
                    wind = f"{live.get('winddirection', '')}风 {live.get('windpower', '')}级".strip()
                if weather_text or forecasts:
                    adverse = bool(_ADVERSE_WEATHER_RE.search(weather_text)) or any(
                        _ADVERSE_WEATHER_RE.search(f["day_weather"] + f["night_weather"]) for f in forecasts[:2]
                    )
                    result = {
                        "city": city, "weather": weather_text or "多云",
                        "temperature_c": temp_c, "wind": wind,
                        "is_adverse": adverse,
                        "adverse_reason": f"{city}预报有不利天气（{weather_text}），建议提前准备室内备选" if adverse else None,
                        "forecasts": forecasts, "source": "live_amap",
                    }
                    return result, "live_amap", f"{city}实时天气：{result['weather']} {temp_c if temp_c is not None else ''}°C"
            except Exception:
                pass
        preset = _MOCK_WEATHER.get(city) or {
            "weather": "多云", "temperature_c": 19, "wind": "微风 2级",
            "is_adverse": False, "adverse_reason": None,
        }
        result = {"city": city, **preset, "forecasts": [], "source": "mock_fallback"}
        return result, "mock_fallback", f"{city}天气（离线回退）：{result['weather']} {result['temperature_c']}°C"

    async def _search_poi(self, req: PoiSearchInput) -> tuple[dict[str, Any], str, str]:
        city = _city_base(req.city)
        if self.amap_web_key:
            try:
                if req.category == "dining" and self._restaurant_search is not None:
                    q = RestaurantQuery(
                        city=city, keyword=req.keyword, near=req.near,
                        max_walk_minutes=req.max_walk_minutes, max_cost_yuan=req.max_cost_yuan,
                        prefer_mild=req.prefer_mild,
                    )
                    found = await self._restaurant_search.search(q)
                    items = [c.model_dump() for c in found[: req.limit]]
                    return {"city": city, "category": req.category, "items": items, "source": "live_amap"}, "live_amap", f"高德检索到 {len(items)} 家{city}餐饮"
                if req.category == "hotel" and self._restaurant_search is not None and req.near:
                    q = RestaurantQuery(city=city, near=req.near, max_walk_minutes=req.max_walk_minutes)
                    async with httpx.AsyncClient(transport=self.transport, trust_env=False) as client:
                        found = await self._restaurant_search.lodging(q, client=client)
                    items = [c.model_dump() for c in found[: req.limit]]
                    return {"city": city, "category": req.category, "items": items, "source": "live_amap"}, "live_amap", f"高德检索到 {len(items)} 家{city}酒店"
                typecodes = {
                    "dining": "050000", "hotel": "100000",
                    "indoor_backup": "140000|060100|050500", "scenic": "110000",
                }[req.category]
                kw = req.keyword or {
                    "dining": "餐厅", "hotel": "酒店",
                    "indoor_backup": "博物馆|美术馆|室内书店", "scenic": "景区",
                }[req.category]
                params: dict[str, Any] = {
                    "region": city, "city_limit": "true", "types": typecodes,
                    "keywords": kw, "page_size": max(10, req.limit * 3), "show_fields": "business",
                }
                path = "/v5/place/text"
                if req.near:
                    near_data = await self._amap_get("/v5/place/text", keywords=req.near, region=city, city_limit="true", page_size=5)
                    pois = near_data.get("pois") or []
                    origin = next((coordinates(p.get("location")) for p in pois if isinstance(p, dict) and coordinates(p.get("location"))), None)
                    if origin:
                        radius = min(6000, 120 * req.max_walk_minutes) if req.max_walk_minutes else 2500
                        params.update(location=origin, radius=radius, sortrule="distance")
                        path = "/v5/place/around"
                data = await self._amap_get(path, **params)
                items = []
                for row in (data.get("pois") or [])[: req.limit]:
                    if not isinstance(row, dict):
                        continue
                    ident = str(row.get("id") or "")
                    name = clean(row.get("name"), 100)
                    if not ident or not name:
                        continue
                    business = row.get("business") if isinstance(row.get("business"), dict) else {}
                    items.append({
                        "id": ident, "name": name, "address": clean(row.get("address"), 120),
                        "category": clean(business.get("keytag"), 60) or clean(row.get("type"), 100).split(";")[-1][:60],
                        "walk_seconds": None,
                        "cost_yuan": positive_number(business.get("cost"), 100000),
                        "rating": positive_number(business.get("rating"), 5),
                        "location": coordinates(row.get("location")),
                    })
                return {"city": city, "category": req.category, "items": items, "source": "live_amap"}, "live_amap", f"高德检索到 {len(items)} 处{city}{req.category}"
            except Exception:
                pass
        fallback = list(_MOCK_POIS.get((city, req.category), []))
        if not fallback:
            label = {"dining": "口碑餐厅", "hotel": "枢纽精选酒店", "indoor_backup": "市博物馆室内展厅", "scenic": "城市地标景区"}[req.category]
            fallback = [{
                "id": f"fb_{req.category}_1", "name": f"{city}{req.near or ''}{label}",
                "address": f"{city}市中心核心区", "category": req.category,
                "walk_seconds": 480, "cost_yuan": 98.0 if req.category == "dining" else None, "rating": 4.7,
            }]
        if req.max_cost_yuan is not None:
            fallback = [i for i in fallback if i.get("cost_yuan") is None or i["cost_yuan"] <= req.max_cost_yuan] or fallback[:1]
        if req.max_walk_minutes is not None:
            fallback = [i for i in fallback if i.get("walk_seconds") is None or i["walk_seconds"] <= req.max_walk_minutes * 60] or fallback[:1]
        items = fallback[: req.limit]
        return {"city": city, "category": req.category, "items": items, "source": "mock_fallback"}, "mock_fallback", f"{city} POI 回退候选 {len(items)} 项"

    async def _resolve_coord(self, value: str, city: str) -> str | None:
        if coord := coordinates(value):
            return coord
        if not self.amap_web_key:
            return None
        try:
            params: dict[str, Any] = {"keywords": value, "page_size": 3}
            if city:
                params.update(region=_city_base(city), city_limit="true")
            data = await self._amap_get("/v5/place/text", **params)
            for row in data.get("pois") or []:
                if isinstance(row, dict) and (coord := coordinates(row.get("location"))):
                    return coord
        except Exception:
            return None
        return None

    async def _walking_eta(self, req: WalkingEtaInput) -> tuple[dict[str, Any], str, str]:
        c_origin = coordinates(req.origin)
        c_dest = coordinates(req.destination)
        if self.amap_web_key:
            try:
                o = c_origin or await self._resolve_coord(req.origin, req.city)
                d = c_dest or await self._resolve_coord(req.destination, req.city)
                if o and d:
                    if o == d:
                        return {"origin": req.origin, "destination": req.destination, "distance_meters": 0,
                                "duration_seconds": 0, "duration_minutes": 0, "source": "live_amap"}, "live_amap", "就在出发点旁（步行 0 分钟）"
                    data = await self._amap_get("/v5/direction/walking", origin=o, destination=d, show_fields="cost")
                    path0 = data["route"]["paths"][0]
                    sec = int(path0["cost"]["duration"])
                    dist = int(path0.get("distance", sec * 1.2))
                    mins = (sec + 59) // 60
                    return {
                        "origin": req.origin, "destination": req.destination,
                        "distance_meters": dist, "duration_seconds": sec,
                        "duration_minutes": mins, "source": "live_amap",
                    }, "live_amap", f"高德步行约 {mins} 分钟（{dist} 米）"
            except Exception:
                pass
        if c_origin and c_dest:
            straight = _haversine_meters(c_origin, c_dest)
            dist = int(round(straight * 1.25))
            sec = int(round(dist / 1.25))
        else:
            dist, sec = 650, 520
        mins = (sec + 59) // 60
        return {
            "origin": req.origin, "destination": req.destination,
            "distance_meters": dist, "duration_seconds": sec,
            "duration_minutes": mins, "source": "mock_fallback",
        }, "mock_fallback", f"步行估算约 {mins} 分钟（{dist} 米，离线回退）"

    async def _export_ics(self, req: CalendarExportInput) -> tuple[dict[str, Any], str, str]:
        def dt(value: datetime) -> str:
            return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        stamp = dt(datetime.now(timezone.utc))
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//ScreenMind//MCP Gateway//ZH",
            "X-WR-CALNAME:" + _ics_escape(req.calendar_name),
        ]
        for ev in req.events:
            lines.extend([
                "BEGIN:VEVENT",
                "UID:" + ev.uid + "@screenmind",
                "DTSTAMP:" + stamp,
                "DTSTART:" + dt(ev.start),
                "DTEND:" + dt(ev.end),
                "SUMMARY:" + _ics_escape(ev.title),
            ])
            if ev.location:
                lines.append("LOCATION:" + _ics_escape(ev.location))
            if ev.description:
                lines.append("DESCRIPTION:" + _ics_escape(ev.description))
            lines.append("END:VEVENT")
        lines.append("END:VCALENDAR")
        content = _fold_ics(lines)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        filename = f"screenmind-trip-{digest[:10]}.ics"
        return {
            "ics_content": content, "sha256": digest,
            "event_count": len(req.events), "filename": filename,
        }, "local", f"已生成 {len(req.events)} 条日程的 ICS 文件"

    async def _build_deeplink(self, req: DeepLinkInput) -> tuple[dict[str, Any], str, str]:
        if req.kind == "amap_nav":
            name = (req.destination_name or req.location or req.label).strip()
            q_name = quote(name, safe="")
            if req.lat is not None and req.lng is not None:
                uri = f"androidamap://navi?sourceApplication=ScreenMind&poiname={q_name}&lat={req.lat:.6f}&lon={req.lng:.6f}&dev=0&style=2"
                fallback = f"https://uri.amap.com/marker?position={req.lng:.6f},{req.lat:.6f}&name={q_name}"
            else:
                uri = f"androidamap://keywordNavi?sourceApplication=ScreenMind&keyword={q_name}&style=2"
                city_q = f"&city={quote(_city_base(req.city), safe='')}" if req.city else ""
                fallback = f"https://uri.amap.com/search?keyword={q_name}{city_q}"
            link = {
                "type": "AMAP_NAV", "target_id": req.target_id, "label": req.label,
                "uri": _safe_uri(uri), "fallback_url": _safe_uri(fallback),
            }
            return link, "local", f"已生成高德导航链接：{name}"
        if req.kind == "calendar_insert":
            link = {
                "type": "CALENDAR_INSERT", "target_id": req.target_id, "label": req.label,
                "uri": _safe_uri("content://com.android.calendar/events"),
                "fallback_url": "",
                "intent_extras": {
                    "title": req.destination_name or req.label,
                    "start_iso": req.start_iso, "end_iso": req.end_iso,
                    "location": req.location or "",
                },
            }
            return link, "local", f"已生成系统日历写入链接：{req.label}"
        if req.kind == "rail_lookup":
            code = (req.service_no or "").strip().upper()
            if code and not _SAFE_SERVICE_RE.fullmatch(code):
                raise ValueError("Invalid rail service number")
            q_code = quote(code, safe="")
            uri = f"https://www.12306.cn/index/index.html?train={q_code}" if code else "https://www.12306.cn/index/index.html"
            link = {
                "type": "RAIL_LOOKUP", "target_id": req.target_id, "label": req.label,
                "uri": _safe_uri(uri), "fallback_url": _safe_uri("https://kyfw.12306.cn/otn/queryTrainInfo/init"),
                "service_no": code or None,
            }
            return link, "local", f"已生成 12306 列车查询链接：{code or req.label}"
        code = (req.service_no or "").strip().upper()
        if code and not _SAFE_SERVICE_RE.fullmatch(code):
            raise ValueError("Invalid flight service number")
        q_code = quote(code, safe="")
        uri = f"https://www.variflight.com/flight/fnum/{q_code}.html" if code else "https://www.variflight.com/"
        link = {
            "type": "FLIGHT_LOOKUP", "target_id": req.target_id, "label": req.label,
            "uri": _safe_uri(uri), "fallback_url": _safe_uri("https://flights.ctrip.com/"),
            "service_no": code or None,
        }
        return link, "local", f"已生成航班动态链接：{code or req.label}"
