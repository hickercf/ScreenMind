"""Read-only weather, indoor Plan-B POIs, dynamic gap POIs, and walking estimates for the live home."""
import asyncio
from collections import OrderedDict
from datetime import datetime, timedelta
from math import asin, ceil, cos, isfinite, radians, sin, sqrt
import re
from time import monotonic

import httpx

from screenmind.restaurant_search import AmapRestaurantSearch, RestaurantQuery, RestaurantSearchError, venue_requirements
from .home_timing import ZONE, event_bounds, event_day

CITIES = {
    "110000": "北京",
    "310000": "上海",
    "440100": "广州",
    "440300": "深圳",
    "330100": "杭州",
    "320500": "苏州",
    "510100": "成都",
}

CITY_CENTERS = {
    "110000": "116.397428,39.909230",
    "310000": "121.473701,31.230416",
    "440100": "113.264385,23.129112",
    "440300": "114.057868,22.543099",
    "330100": "120.155070,30.274084",
    "320500": "120.585315,31.298974",
    "510100": "104.066541,30.572269",
}

WALK_BUFFER_MINUTES = 5
_AMAP = "https://restapi.amap.com"
_ADVERSE_WEATHER_RE = re.compile(r"雨|雷|雪|台风|沙尘|雾霾|大风|冰雹|暴|冻|扬沙")

# City-aware indoor fallback alternatives when AMap is offline or not yet loaded.
CITY_INDOOR_FALLBACKS: dict[str, list[dict[str, object]]] = {
    "110000": [
        {"placeId": "fallback_bj_uuc", "name": "UCCA 尤伦斯当代艺术中心", "address": "朝阳区酒仙桥路 4 号 798 艺术区", "category": "美术馆", "walkMinutes": 8, "distanceMeters": 620},
        {"placeId": "fallback_bj_pageone", "name": "PageOne 书店（三里屯店）", "address": "朝阳区三里屯太古里南区", "category": "书店", "walkMinutes": 6, "distanceMeters": 450},
    ],
    "310000": [
        {"placeId": "fallback_sh_wam", "name": "西岸美术馆 · 室内特展", "address": "徐汇区龙腾大道 2600 号", "category": "美术馆", "walkMinutes": 7, "distanceMeters": 520},
        {"placeId": "fallback_sh_tsutaya", "name": "上生新所 · 茑屋书店", "address": "长宁区延安西路 1262 号", "category": "书店", "walkMinutes": 6, "distanceMeters": 460},
    ],
    "330100": [
        {"placeId": "fallback_hz_zjam", "name": "浙江美术馆（室内避雨特展）", "address": "上城区南山路 138 号", "category": "美术馆", "walkMinutes": 7, "distanceMeters": 540},
        {"placeId": "fallback_hz_owspace", "name": "单向空间 · 乐堤港书店", "address": "拱墅区丽水路 58 号", "category": "书店", "walkMinutes": 9, "distanceMeters": 680},
    ],
    "320500": [
        {"placeId": "fallback_sz_museum", "name": "苏州博物馆本馆（室内展厅）", "address": "姑苏区东北街 204 号", "category": "博物馆", "walkMinutes": 6, "distanceMeters": 480},
        {"placeId": "fallback_sz_eslite", "name": "诚品生活苏州（室内书店与茶歇）", "address": "苏州工业园区月廊街 8 号", "category": "书店", "walkMinutes": 8, "distanceMeters": 610},
    ],
    "440100": [
        {"placeId": "fallback_gz_gdm", "name": "广东省博物馆（室内常设展）", "address": "天河区珠江东路 2 号", "category": "博物馆", "walkMinutes": 7, "distanceMeters": 520},
        {"placeId": "fallback_gz_fangsuo", "name": "方所书店 · 太古汇", "address": "天河区天河路 383 号", "category": "书店", "walkMinutes": 5, "distanceMeters": 390},
    ],
    "440300": [
        {"placeId": "fallback_szn_moca", "name": "深圳市当代艺术与城市规划馆", "address": "福田区福中路 184 号", "category": "艺术馆", "walkMinutes": 6, "distanceMeters": 470},
        {"placeId": "fallback_szn_qianyan", "name": "前檐书店 · 深圳湾万象城", "address": "南山区科苑南路 2888 号", "category": "书店", "walkMinutes": 7, "distanceMeters": 530},
    ],
    "510100": [
        {"placeId": "fallback_cd_museum", "name": "成都博物馆（室内特展）", "address": "青羊区小河街 1 号", "category": "博物馆", "walkMinutes": 6, "distanceMeters": 450},
        {"placeId": "fallback_cd_fangsuo", "name": "方所书店 · 太古里地下空间", "address": "锦江区中纱帽街 8 号", "category": "书店", "walkMinutes": 5, "distanceMeters": 380},
    ],
}

CITY_GAP_FALLBACKS: dict[str, dict[str, list[dict[str, object]]]] = {
    "110000": {
        "sunny": [
            {"placeId": "gap_bj_s1", "title": "三联韬奋书店 · 静谧阅读角", "category": "书店", "address": "东城区美术馆东街 22 号", "walkMinutes": 7, "distanceMeters": 520, "durationMinutes": 75, "note": "安静电源位 · 顺路充电小憩"},
            {"placeId": "gap_bj_s2", "title": "五道营独立手冲咖啡馆", "category": "咖啡厅", "address": "东城区五道营胡同", "walkMinutes": 6, "distanceMeters": 440, "durationMinutes": 60, "note": "胡同手冲 · 避开高峰"},
        ],
        "rainy": [
            {"placeId": "gap_bj_r1", "title": "中国美术馆室内特展", "category": "美术馆", "address": "东城区五四大街 1 号", "walkMinutes": 8, "distanceMeters": 610, "durationMinutes": 90, "note": "全程室内避雨 · 免费预约"},
            {"placeId": "gap_bj_r2", "title": "单向空间室内书店茶席", "category": "书店", "address": "朝阳区七圣中街 12 号", "walkMinutes": 6, "distanceMeters": 430, "durationMinutes": 60, "note": "雨天听雨阅读 · 含安静办公位"},
        ],
    },
    "310000": {
        "sunny": [
            {"placeId": "gap_sh_s1", "title": "西岸美术馆特展", "category": "美术馆", "address": "徐汇区龙腾大道 2600 号", "walkMinutes": 8, "distanceMeters": 620, "durationMinutes": 90, "note": "沉浸看展 1.5h · 沿江顺路"},
            {"placeId": "gap_sh_s2", "title": "安福路独立手冲咖啡馆", "category": "咖啡厅", "address": "徐汇区安福路", "walkMinutes": 5, "distanceMeters": 360, "durationMinutes": 60, "note": "静谧办公位 · 距下一程顺路"},
        ],
        "rainy": [
            {"placeId": "gap_sh_r1", "title": "西岸美术馆 · 室内避雨特展", "category": "美术馆", "address": "徐汇区龙腾大道 2600 号", "walkMinutes": 7, "distanceMeters": 540, "durationMinutes": 90, "note": "室内连廊直达 · 全程不淋雨"},
            {"placeId": "gap_sh_r2", "title": "上生新所 · 茑屋书店手冲角", "category": "书店", "address": "长宁区延安西路 1262 号", "walkMinutes": 6, "distanceMeters": 450, "durationMinutes": 60, "note": "百年建筑室内空间 · 听雨办公"},
        ],
    },
    "330100": {
        "sunny": [
            {"placeId": "gap_hz_s1", "title": "南山路独立手冲茶咖", "category": "咖啡厅", "address": "上城区南山路", "walkMinutes": 6, "distanceMeters": 420, "durationMinutes": 60, "note": "西湖畔林荫漫步 · 安静办公位"},
            {"placeId": "gap_hz_s2", "title": "中国美术学院美术馆", "category": "美术馆", "address": "上城区南山路 218 号", "walkMinutes": 8, "distanceMeters": 590, "durationMinutes": 90, "note": "建筑美学展厅 · 人少清幽"},
        ],
        "rainy": [
            {"placeId": "gap_hz_r1", "title": "浙江美术馆室内特展", "category": "美术馆", "address": "上城区南山路 138 号", "walkMinutes": 7, "distanceMeters": 540, "durationMinutes": 90, "note": "避雨优选 · 沉浸观展 1.5h"},
            {"placeId": "gap_hz_r2", "title": "单向空间 · 室内书店咖啡", "category": "书店", "address": "拱墅区丽水路 58 号", "walkMinutes": 8, "distanceMeters": 610, "durationMinutes": 60, "note": "全程室内 · 热茶与电源位"},
        ],
    },
    "320500": {
        "sunny": [
            {"placeId": "gap_sz_s1", "title": "平江路河畔独立茶馆", "category": "茶馆", "address": "姑苏区平江历史街区", "walkMinutes": 5, "distanceMeters": 380, "durationMinutes": 60, "note": "临河评弹清茶 · 行程缓冲"},
            {"placeId": "gap_sz_s2", "title": "苏州博物馆西馆特展", "category": "博物馆", "address": "高新区长江路 399 号", "walkMinutes": 9, "distanceMeters": 680, "durationMinutes": 90, "note": "空间宽敞 · 顺路文化补给"},
        ],
        "rainy": [
            {"placeId": "gap_sz_r1", "title": "诚品生活苏州 · 室内书店", "category": "书店", "address": "工业园区月廊街 8 号", "walkMinutes": 7, "distanceMeters": 520, "durationMinutes": 90, "note": "全程室内避雨 · 咖啡与阅读"},
            {"placeId": "gap_sz_r2", "title": "苏作工艺馆室内展厅", "category": "博物馆", "address": "姑苏区西北街", "walkMinutes": 6, "distanceMeters": 460, "durationMinutes": 60, "note": "听雨赏苏工 · 安静小憩"},
        ],
    },
    "440100": {
        "sunny": [
            {"placeId": "gap_gz_s1", "title": "东山口独立手冲咖啡馆", "category": "咖啡厅", "address": "越秀区恤孤院路", "walkMinutes": 6, "distanceMeters": 450, "durationMinutes": 60, "note": "红砖洋房咖啡 · 静谧充电"},
            {"placeId": "gap_gz_s2", "title": "广东省博物馆特展", "category": "博物馆", "address": "天河区珠江东路 2 号", "walkMinutes": 8, "distanceMeters": 600, "durationMinutes": 90, "note": "岭南文化展厅 · 空调舒适"},
        ],
        "rainy": [
            {"placeId": "gap_gz_r1", "title": "方所书店 · 太古汇室内空间", "category": "书店", "address": "天河区天河路 383 号", "walkMinutes": 5, "distanceMeters": 390, "durationMinutes": 75, "note": "地铁直连不淋雨 · 咖啡阅读"},
            {"placeId": "gap_gz_r2", "title": "广州艺术博物院新馆", "category": "美术馆", "address": "海珠区艺苑路 198 号", "walkMinutes": 9, "distanceMeters": 690, "durationMinutes": 90, "note": "室内大空间避雨"},
        ],
    },
    "440300": {
        "sunny": [
            {"placeId": "gap_szn_s1", "title": "华侨城创意园手冲咖啡", "category": "咖啡厅", "address": "南山区香山东街", "walkMinutes": 6, "distanceMeters": 440, "durationMinutes": 60, "note": "林荫安静工位 · 顺路补给"},
            {"placeId": "gap_szn_s2", "title": "海上世界文化艺术中心", "category": "美术馆", "address": "南山区望海路 1187 号", "walkMinutes": 8, "distanceMeters": 610, "durationMinutes": 90, "note": "海景设计展 · 视野开阔"},
        ],
        "rainy": [
            {"placeId": "gap_szn_r1", "title": "前檐书店 · 室内静谧阅读", "category": "书店", "address": "南山区科苑南路 2888 号", "walkMinutes": 6, "distanceMeters": 470, "durationMinutes": 75, "note": "室内避雨 · 舒适茶歇"},
            {"placeId": "gap_szn_r2", "title": "深圳当代艺术与城市规划馆", "category": "艺术馆", "address": "福田区福中路 184 号", "walkMinutes": 7, "distanceMeters": 530, "durationMinutes": 90, "note": "全程室内特展"},
        ],
    },
    "510100": {
        "sunny": [
            {"placeId": "gap_cd_s1", "title": "玉林路独立手冲咖啡馆", "category": "咖啡厅", "address": "武侯区玉林西路", "walkMinutes": 5, "distanceMeters": 370, "durationMinutes": 60, "note": "街区慢节奏 · 安静电源位"},
            {"placeId": "gap_cd_s2", "title": "人民公园鹤鸣茶社", "category": "茶馆", "address": "青羊区少城路 12 号", "walkMinutes": 7, "distanceMeters": 520, "durationMinutes": 75, "note": "竹椅盖碗茶 · 舒缓行程节奏"},
        ],
        "rainy": [
            {"placeId": "gap_cd_r1", "title": "方所书店 · 太古里地下室内", "category": "书店", "address": "锦江区中纱帽街 8 号", "walkMinutes": 5, "distanceMeters": 380, "durationMinutes": 75, "note": "全程室内避雨 · 咖啡阅读"},
            {"placeId": "gap_cd_r2", "title": "成都博物馆室内特展", "category": "博物馆", "address": "青羊区小河街 1 号", "walkMinutes": 6, "distanceMeters": 450, "durationMinutes": 90, "note": "沉浸看展 1.5h · 不惧降雨"},
        ],
    },
}

_GENERIC_INDOOR_FALLBACKS = [
    {"placeId": "fallback_generic_museum", "name": "城市美术馆 · 室内特展", "address": "市中心文化片区", "category": "美术馆", "walkMinutes": 8, "distanceMeters": 600},
    {"placeId": "fallback_generic_bookshop", "name": "独立书店 · 室内咖啡角", "address": "周边步行可达", "category": "书店", "walkMinutes": 6, "distanceMeters": 450},
]

_GENERIC_GAP_FALLBACKS = {
    "sunny": [
        {"placeId": "gap_gen_s1", "title": "周边独立手冲咖啡馆", "category": "咖啡厅", "address": "下一程沿途", "walkMinutes": 6, "distanceMeters": 420, "durationMinutes": 60, "note": "静谧办公位 · 距出发顺路"},
        {"placeId": "gap_gen_s2", "title": "城市美术馆 / 主题特展", "category": "美术馆", "address": "市中心文化区", "walkMinutes": 8, "distanceMeters": 620, "durationMinutes": 90, "note": "沉浸看展 1.5h · 节奏舒适"},
    ],
    "rainy": [
        {"placeId": "gap_gen_r1", "title": "室内艺术展厅 · 全程避雨", "category": "美术馆", "address": "地铁连廊直达", "walkMinutes": 7, "distanceMeters": 540, "durationMinutes": 90, "note": "雨天优先 · 室内舒缓补给"},
        {"placeId": "gap_gen_r2", "title": "独立书店手冲茶咖空间", "category": "书店", "address": "周边室内步行可达", "walkMinutes": 6, "distanceMeters": 430, "durationMinutes": 60, "note": "室内听雨小憩 · 含电源位"},
    ],
}


def city_view(code):
    return {"code": code, "name": CITIES[code]} if code in CITIES else None


def city_code_for_name(name: str | None) -> str | None:
    if not isinstance(name, str) or not name.strip():
        return None
    cleaned = name.strip().removesuffix("市")
    for code, city_name in CITIES.items():
        if city_name == cleaned or city_name in cleaned:
            return code
    return None


def is_adverse_weather(weather: dict | None) -> tuple[bool, str]:
    if not isinstance(weather, dict):
        return False, ""
    if weather.get("status") not in (None, "available"):
        return False, ""
    condition = str(weather.get("condition") or weather.get("weather") or "").strip()
    if not condition:
        return False, ""
    if _ADVERSE_WEATHER_RE.search(condition):
        temp = weather.get("temperatureC") if "temperatureC" in weather else weather.get("temperature_c")
        temp_text = f" {temp:g}°C" if isinstance(temp, (int, float)) else ""
        return True, f"{condition}{temp_text}"
    return False, ""


def weather_mode_from_snapshot(weather: dict | None) -> str:
    if not isinstance(weather, dict) or weather.get("status") != "available":
        return "unknown"
    adverse, _ = is_adverse_weather(weather)
    return "rainy" if adverse else "sunny"


def _parse_coord(coord: str | None) -> tuple[float, float] | None:
    if not isinstance(coord, str) or "," not in coord:
        return None
    try:
        lng_s, lat_s = coord.split(",", 1)
        lng, lat = float(lng_s), float(lat_s)
        if -180 <= lng <= 180 and -90 <= lat <= 90:
            return lng, lat
    except ValueError:
        pass
    return None


def _haversine_meters(coord_a: str | None, coord_b: str | None) -> int | None:
    a, b = _parse_coord(coord_a), _parse_coord(coord_b)
    if a is None or b is None:
        return None
    lng1, lat1 = map(radians, a)
    lng2, lat2 = map(radians, b)
    dlng, dlat = lng2 - lng1, lat2 - lat1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlng / 2) ** 2
    return int(round(2 * 6371000 * asin(min(1.0, sqrt(h)))))


def _coord_bucket(coord: str | None) -> str:
    parsed = _parse_coord(coord)
    if parsed is None:
        return ""
    return f"{parsed[0]:.2f},{parsed[1]:.2f}"


class ProviderUnavailable(Exception):
    """The current response cannot be used."""


class HomeContext:
    def __init__(self, client, api_key):
        self.client = client
        self.api_key = api_key
        self.cache = OrderedDict()
        self.inflight = {}
        self.capacity = asyncio.Semaphore(6)

    @property
    def enabled(self):
        return bool(self.api_key)

    async def request(self, path, **params):
        if not self.enabled:
            raise ProviderUnavailable
        try:
            async with asyncio.timeout(5), self.capacity:
                response = await self.client.get(_AMAP + path, params={**params, "key": self.api_key})
                response.raise_for_status()
                result = response.json()
        except (TimeoutError, httpx.HTTPError, ValueError):
            raise ProviderUnavailable from None
        if not isinstance(result, dict) or str(result.get("status")) != "1":
            raise ProviderUnavailable
        return result

    def cached(self, key):
        entry = self.cache.get(key)
        if entry is not None:
            expires, value = entry
            if monotonic() < expires:
                return value
            del self.cache[key]
        return None

    async def load(self, key, ttl, fetch):
        cached = self.cached(key)
        if cached is not None:
            return cached
        task = self.inflight.get(key)
        if task is None:
            async def run():
                try:
                    try:
                        result = await fetch()
                    except ProviderUnavailable:
                        result = {"status": "unavailable"}
                    expire_after = ttl if result["status"] == "available" else 20
                    self.cache[key] = (monotonic() + expire_after, result)
                    self.cache.move_to_end(key)
                    if len(self.cache) > 256:
                        self.cache.popitem(last=False)
                    return result
                finally:
                    self.inflight.pop(key, None)
            task = asyncio.create_task(run())
            self.inflight[key] = task
        return await asyncio.shield(task)

    async def close(self):
        tasks = list(self.inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def recommendations(self, owner, query):
        async def fetch():
            search = AmapRestaurantSearch(self.api_key)
            try:
                async with asyncio.timeout(20), self.capacity:
                    if query.kind == "hotel":
                        choices = await search.lodging(query, client=self.client)
                    else:
                        restaurant = RestaurantQuery(city=query.city, near=query.near, max_walk_minutes=query.max_walk_minutes,
                            max_cost_yuan=query.budget_yuan, prefer_mild=query.prefer_mild)
                        choices = await search.search(restaurant, client=self.client)
            except RestaurantSearchError as exc:
                text = str(exc).replace("集合点", "指定地标")
                if query.kind == "hotel" and "查询餐厅" in text:
                    text = "高德地图暂时无法查询住宿，请稍后重试。"
                return {"status": "unavailable", "message": text}
            except TimeoutError:
                return {"status": "unavailable", "message": "地点查询超时，请稍后重试。"}
            options = []
            for item in choices:
                reasons = []
                if item.walk_seconds is not None:
                    reasons.append(f"从{query.near}步行约 {ceil(item.walk_seconds / 60)} 分钟"
                                   if item.walk_seconds else f"就在{query.near}旁")
                if item.cost_yuan is not None:
                    reasons.append(f"高德参考人均 {item.cost_yuan:g} 元")
                if item.category:
                    reasons.append(item.category)
                options.append({"placeId": item.id, "name": item.name, "address": item.address, "reasons": reasons})
            return {"status": "available", "options": options} if options else {
                "status": "empty", "message": "这次没有查到可核实的候选，请试着调整地标、步行范围或预算。"}

        reply = await self.load(("travel-venues", owner, query.model_dump_json()), 300, fetch) if self.enabled else {
            "status": "unavailable", "message": "地点查询暂不可用。"}
        notice = ("请核对所选日期的房价、房态和最晚入住时间。" if query.kind == "hotel"
                  else "请向门店核实口味、实时等位和订位情况。")
        return {**reply, "source": "高德地图", "requirements": venue_requirements(query), "notice": notice}

    async def refresh_weather(self, code):
        async def fetch():
            reply = await self.request("/v3/weather/weatherInfo", city=code, extensions="base")
            try:
                item = reply["lives"][0]
                reported = datetime.fromisoformat(item["reporttime"])
                if reported.tzinfo is None:
                    reported = reported.replace(tzinfo=ZONE)
                temp = float(item["temperature"])
                condition = item["weather"].strip()
                if not isfinite(temp) or not condition:
                    raise ValueError
            except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                raise ProviderUnavailable from None
            return {"status": "available", "condition": condition, "temperatureC": temp,
                    "reportedAt": reported.isoformat(), "source": "amap"}

        return await self.load(("weather", code), 900, fetch)

    def weather(self, code):
        if not city_view(code):
            return {"status": "city_needed"}
        key = ("weather", code)
        prior = self.cache.get(key)
        if prior and prior[1]["status"] == "unavailable":
            # Keep the fallback stable after the retry delay. A user refresh can retry.
            return prior[1]
        if key in self.inflight:
            return {"status": "loading"}
        cached = self.cached(key)
        if cached and cached["status"] == "available":
            if datetime.now(ZONE) - datetime.fromisoformat(cached["reportedAt"]) > timedelta(hours=2):
                return {"status": "stale", "reportedAt": cached["reportedAt"], "source": "amap"}
        return cached or {"status": "not_loaded" if self.enabled else "unavailable"}

    @staticmethod
    def place(item):
        if not isinstance(item, dict):
            return None
        pid, name, coords = item.get("id"), item.get("name"), item.get("location")
        if not all(isinstance(v, str) and v.strip() for v in (pid, name, coords)):
            return None
        if len(pid) > 64 or any(not (c.isascii() and (c.isalnum() or c in "-_")) for c in pid):
            return None
        try:
            lng, lat = map(float, coords.split(","))
            if not (-180 <= lng <= 180 and -90 <= lat <= 90):
                return None
        except ValueError:
            return None
        address = item.get("address")
        return {"placeId": pid, "name": name.strip()[:120],
                "address": address.strip()[:200] if isinstance(address, str) else "",
                "coord": f"{lng:.6f},{lat:.6f}"}

    def cached_place_coord(self, place_id: str | None) -> str | None:
        if not place_id:
            return None
        entry = self.cached(("place", place_id))
        if entry and entry.get("status") == "available":
            return (entry.get("place") or {}).get("coord")
        return None

    async def search(self, code, query):
        try:
            reply = await self.request("/v5/place/text", region=code, city_limit="true",
                                       keywords=query, page_size=8)
            if not isinstance(reply.get("pois"), list):
                raise ProviderUnavailable
        except ProviderUnavailable:
            return {"status": "unavailable", "items": []}
        places = [p for item in reply["pois"][:8] if (p := self.place(item))]
        return {"status": "available" if places else "empty",
                "items": [{k: p[k] for k in ("placeId", "name", "address")} for p in places]}

    async def resolve_place(self, place_id):
        async def fetch():
            reply = await self.request("/v5/place/detail", id=place_id)
            items = reply.get("pois")
            if not isinstance(items, list):
                raise ProviderUnavailable
            for item in items:
                if (place := self.place(item)) and place["placeId"] == place_id:
                    return {"status": "available", "place": place}
            return {"status": "empty"}
        return await self.load(("place", place_id), 600, fetch)

    async def _estimate_walk_coords(self, origin_coord: str, dest_coord: str) -> tuple[int | None, int | None]:
        """Compute walking minutes and distance in meters via AMap, falling back to haversine."""
        try:
            reply = await self.request("/v5/direction/walking", origin=origin_coord,
                                       destination=dest_coord, show_fields="cost")
            paths = (reply.get("route") or {}).get("paths") or []
            if paths:
                duration = int(paths[0]["cost"]["duration"])
                distance = int(paths[0]["distance"])
                if duration >= 0 and distance >= 0:
                    return max(1, ceil(duration / 60)), distance
        except (ProviderUnavailable, KeyError, IndexError, TypeError, ValueError):
            pass
        meters = _haversine_meters(origin_coord, dest_coord)
        if meters is None:
            return None, None
        return max(1, ceil(meters / 75)), meters

    async def refresh_indoor_alternatives(
        self,
        city_code: str | None,
        *,
        near_coord: str | None = None,
        near_name: str | None = None,
        limit: int = 3,
    ) -> dict:
        """Fetch live nearby indoor AMap POIs (museums, bookstores, cafes) for rainy Plan-B."""
        resolved_code = city_code if city_code in CITIES else city_code_for_name(near_name)
        origin_coord = near_coord or (CITY_CENTERS.get(resolved_code) if resolved_code else None)
        cache_key = ("indoor_alt", resolved_code or "", _coord_bucket(origin_coord))

        async def fetch():
            if not self.enabled or (not origin_coord and not resolved_code):
                raise ProviderUnavailable
            if origin_coord:
                reply = await self.request(
                    "/v5/place/around",
                    location=origin_coord,
                    radius=3000,
                    keywords="美术馆|博物馆|书店|咖啡馆",
                    types="140000|050500|060100",
                    sortrule="distance",
                    page_size=10,
                )
            else:
                reply = await self.request(
                    "/v5/place/text",
                    region=resolved_code,
                    city_limit="true",
                    keywords="美术馆|博物馆|书店|室内展览",
                    page_size=10,
                )
            pois = reply.get("pois")
            if not isinstance(pois, list):
                raise ProviderUnavailable
            parsed = []
            for raw in pois[:8]:
                p = self.place(raw)
                if not p:
                    continue
                category = str(raw.get("type") or "").split(";")[-1].strip() or "室内空间"
                parsed.append({**p, "category": category[:40]})
            if not parsed:
                return {"status": "empty", "items": []}
            selected = parsed[:limit]
            if origin_coord:
                walks = await asyncio.gather(
                    *(self._estimate_walk_coords(origin_coord, item["coord"]) for item in selected),
                    return_exceptions=True,
                )
                for item, walk in zip(selected, walks):
                    if isinstance(walk, tuple):
                        item["walkMinutes"], item["distanceMeters"] = walk
            return {
                "status": "available",
                "items": [
                    {
                        "placeId": item["placeId"],
                        "name": item["name"],
                        "address": item["address"],
                        "category": item["category"],
                        "walkMinutes": item.get("walkMinutes"),
                        "distanceMeters": item.get("distanceMeters"),
                        "coord": item["coord"],
                        "source": "amap",
                    }
                    for item in selected
                ],
            }

        return await self.load(cache_key, 600, fetch)

    def indoor_alternatives(
        self,
        city_code: str | None,
        *,
        near_coord: str | None = None,
        near_name: str | None = None,
        limit: int = 3,
    ) -> list[dict]:
        """Non-blocking read of cached AMap indoor POIs with city-aware graceful fallback."""
        resolved_code = city_code if city_code in CITIES else city_code_for_name(near_name)
        origin_coord = near_coord or (CITY_CENTERS.get(resolved_code) if resolved_code else None)
        for key in (
            ("indoor_alt", resolved_code or "", _coord_bucket(origin_coord)),
            ("indoor_alt", resolved_code or "", ""),
        ):
            cached = self.cached(key)
            if cached and cached.get("status") == "available" and cached.get("items"):
                return [dict(item) for item in cached["items"][:limit]]
        fallbacks = CITY_INDOOR_FALLBACKS.get(resolved_code or "", _GENERIC_INDOOR_FALLBACKS)
        return [{**item, "source": "fallback"} for item in fallbacks[:limit]]

    async def refresh_gap_spots(
        self,
        city_code: str | None,
        *,
        lat: float | None = None,
        lng: float | None = None,
        anchor_place_id: str | None = None,
        is_rainy: bool = False,
        limit: int = 3,
    ) -> dict:
        """Fetch live nearby cafes/exhibitions/parks with walking ETA for 3h+ gap micro-capsules."""
        origin_coord = None
        if anchor_place_id:
            resolved = await self.resolve_place(anchor_place_id)
            if resolved.get("status") == "available":
                origin_coord = (resolved.get("place") or {}).get("coord")
        if origin_coord is None and lat is not None and lng is not None:
            origin_coord = f"{lng:.6f},{lat:.6f}"
        if origin_coord is None and city_code in CITY_CENTERS:
            origin_coord = CITY_CENTERS[city_code]
        weather_tag = "rainy" if is_rainy else "sunny"
        cache_key = ("gap_spots", city_code or "", _coord_bucket(origin_coord), weather_tag)

        async def fetch():
            if not self.enabled or (not origin_coord and not city_code):
                raise ProviderUnavailable
            keywords = "美术馆|书店|咖啡馆" if is_rainy else "咖啡馆|美术馆|公园|书店"
            types = "140000|050500|060100" if is_rainy else "050500|140000|110101|060100"
            if origin_coord:
                reply = await self.request(
                    "/v5/place/around",
                    location=origin_coord,
                    radius=2500,
                    keywords=keywords,
                    types=types,
                    sortrule="distance",
                    page_size=10,
                )
            else:
                reply = await self.request(
                    "/v5/place/text",
                    region=city_code,
                    city_limit="true",
                    keywords=keywords,
                    page_size=10,
                )
            pois = reply.get("pois")
            if not isinstance(pois, list):
                raise ProviderUnavailable
            parsed = []
            seen_names = set()
            for raw in pois[:10]:
                p = self.place(raw)
                if not p or p["name"] in seen_names:
                    continue
                seen_names.add(p["name"])
                category = str(raw.get("type") or "").split(";")[-1].strip() or "顺路去处"
                parsed.append({**p, "category": category[:40]})
            if not parsed:
                return {"status": "empty", "items": []}
            selected = parsed[:limit]
            if origin_coord:
                walks = await asyncio.gather(
                    *(self._estimate_walk_coords(origin_coord, item["coord"]) for item in selected),
                    return_exceptions=True,
                )
                for item, walk in zip(selected, walks):
                    if isinstance(walk, tuple):
                        item["walkMinutes"], item["distanceMeters"] = walk
            return {
                "status": "available",
                "items": [
                    {
                        "placeId": item["placeId"],
                        "title": item["name"],
                        "address": item["address"],
                        "category": item["category"],
                        "walkMinutes": item.get("walkMinutes"),
                        "distanceMeters": item.get("distanceMeters"),
                        "durationMinutes": 90 if any(k in item["category"] for k in ("美术馆", "博物馆", "展览", "公园")) else 60,
                        "coord": item["coord"],
                        "source": "amap",
                    }
                    for item in selected
                ],
            }

        return await self.load(cache_key, 600, fetch)

    def gap_spots_for(
        self,
        city_code: str | None,
        *,
        lat: float | None = None,
        lng: float | None = None,
        anchor_coord: str | None = None,
        start_time: str = "12:00",
        gap_minutes: int = 210,
        is_rainy: bool = False,
        limit: int = 3,
    ) -> list[dict]:
        """Non-blocking read of dynamic gap micro-capsule POIs (live AMap cache -> city-aware fallback)."""
        weather_tag = "rainy" if is_rainy else "sunny"
        origin_coord = anchor_coord
        if origin_coord is None and lat is not None and lng is not None:
            origin_coord = f"{lng:.6f},{lat:.6f}"
        if origin_coord is None and city_code in CITY_CENTERS:
            origin_coord = CITY_CENTERS[city_code]

        raw_items = None
        for key in (
            ("gap_spots", city_code or "", _coord_bucket(origin_coord), weather_tag),
            ("gap_spots", city_code or "", "", weather_tag),
            ("gap_spots", "", _coord_bucket(origin_coord), weather_tag),
        ):
            cached = self.cached(key)
            if cached and cached.get("status") == "available" and cached.get("items"):
                raw_items = cached["items"]
                break

        source_is_fallback = False
        if not raw_items:
            source_is_fallback = True
            city_pool = CITY_GAP_FALLBACKS.get(city_code or "", _GENERIC_GAP_FALLBACKS)
            raw_items = city_pool.get(weather_tag) or city_pool["sunny"]

        max_stay = max(30, min(90, gap_minutes - 60))
        spots = []
        for idx, item in enumerate(raw_items[:limit]):
            stay = min(int(item.get("durationMinutes") or 60), max_stay)
            walk_min = item.get("walkMinutes")
            dist_m = item.get("distanceMeters")
            walk_str = f"步行 {walk_min}m" if walk_min is not None else "附近顺路"
            dist_str = f"距离 {dist_m}m" if dist_m is not None else "周边可达"
            note = item.get("note") or item.get("category") or "顺路轻去处"
            subtitle = f"{walk_str} · {note} · 停留 {stay} 分钟"
            address = item.get("address") or ""
            detail_parts = [start_time, dist_str, address or note]
            spots.append({
                "time": start_time,
                "title": item["title"],
                "subtitle": subtitle,
                "detail": " · ".join(p for p in detail_parts if p),
                "durationMinutes": stay,
                "walkMinutes": walk_min,
                "distanceMeters": dist_m,
                "placeId": item.get("placeId"),
                "address": address,
                "category": item.get("category") or "推荐去处",
                "source": "fallback" if source_is_fallback else item.get("source", "amap"),
            })
        return spots

    async def refresh_walk(self, origin, destination):
        async def fetch():
            a, b = await asyncio.gather(self.resolve_place(origin), self.resolve_place(destination))
            if not all(record["status"] == "available" for record in (a, b)):
                raise ProviderUnavailable
            reply = await self.request("/v5/direction/walking", origin=a["place"]["coord"],
                                       destination=b["place"]["coord"], origin_id=origin,
                                       destination_id=destination, show_fields="cost")
            try:
                paths = reply["route"]["paths"]
                if paths == []:
                    return {"status": "empty"}
                route = paths[0]
                duration, distance = int(route["cost"]["duration"]), int(route["distance"])
                if duration < 0 or distance < 0:
                    raise ValueError
            except (KeyError, IndexError, TypeError, ValueError):
                raise ProviderUnavailable from None
            return {"status": "available", "routeMinutes": ceil(duration / 60), "distanceMeters": distance,
                    "estimatedAt": datetime.now(ZONE).isoformat(), "source": "amap"}
        return await self.load(("walk", origin, destination), 600, fetch)

    def commute(self, first, second, day, places):
        first_start, first_end = event_bounds(first, day)
        second_start, _ = event_bounds(second, day)
        result = {"fromEventId": first["id"], "toEventId": second["id"], "mode": "walking"}
        if not (first_start and first_end and second_start):
            return dict(result, status="time_needed")
        gap = int((second_start - first_end).total_seconds() // 60)
        result["gapMinutes"] = gap
        if gap < 0:
            return dict(result, status="overlap")
        origin, destination = places.get(first["id"]), places.get(second["id"])
        if not origin or not destination:
            return dict(result, status="place_needed")
        estimate = self.cached(("walk", origin["placeId"], destination["placeId"]))
        if not estimate:
            return dict(result, status="not_loaded" if self.enabled else "unavailable")
        if estimate["status"] != "available":
            return dict(result, **estimate)
        remaining = gap - estimate["routeMinutes"] - WALK_BUFFER_MINUTES
        return dict(result, **estimate, bufferMinutes=WALK_BUFFER_MINUTES, remainingMinutes=remaining)

    @staticmethod
    def pairs(cards, day):
        reference = datetime.now(ZONE).date()
        timed = []
        for card in cards:
            if card.get("allDay") or card["lifecycleStage"] == "ARCHIVED" or event_day(card, reference) != day:
                continue
            start, _ = event_bounds(card, day)
            if start is not None:
                timed.append((start, card["id"], card))
        timed.sort(key=lambda item: (item[0], item[1]))
        ordered = [item[2] for item in timed]
        return zip(ordered, ordered[1:])

    def snapshot(self, settings, cards, day):
        code = settings.get("homeCityCode")
        places = settings.get("homePlaces", {})
        visible_places = {c["id"]: places[c["id"]] for c in cards if c["id"] in places}
        weather = self.weather(code) if day == datetime.now(ZONE).date() else {"status": "not_for_date"}
        return {"cityOptions": [city_view(code) for code in CITIES], "city": city_view(code),
                "weather": weather, "places": visible_places,
                "commutes": [self.commute(a, b, day, places) for a, b in self.pairs(cards, day)]}
