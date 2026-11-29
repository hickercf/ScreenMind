"""Read-only restaurant POIs and walking estimates from the Amap Web API."""
import asyncio
from contextlib import nullcontext
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

import httpx
from pydantic import Field, StringConstraints

from .models import Identifier, StrictModel


BASE_URL = "https://restapi.amap.com"
MAX_CHOICES = 3
_DRINK_OR_DESSERT = re.compile(r"咖啡|茶艺馆|茶座|奶茶|甜品|糕点|面包")
_MILD_CATEGORY = re.compile(r"清汤|粤菜|广东菜|粥|烩面|刀削面|家常菜|饺子|馄饨")
_SPICY_SPECIALTY = re.compile(r"麻辣|香辣|酸辣|川菜|四川菜|湘菜|湖南菜|重庆小吃")
_MILD_SEARCH_TERMS = "清汤面|粥|粤菜|饺子|烩面|刀削面"


class RestaurantQuery(StrictModel):
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)] | None = None
    near: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    max_walk_minutes: int | None = Field(default=None, ge=1, le=60)
    max_cost_yuan: int | None = Field(default=None, ge=1, le=100000)
    prefer_mild: bool = False


class RestaurantChoice(StrictModel):
    id: Identifier
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(max_length=120)
    category: str = Field(max_length=60)
    walk_seconds: int | None = Field(default=None, ge=0)
    cost_yuan: float | None = Field(default=None, gt=0)
    rating: float | None = Field(default=None, gt=0, le=5)


class TravelVenueRequest(StrictModel):
    kind: Literal["restaurant", "hotel"]
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    near: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    max_walk_minutes: int | None = Field(default=None, ge=1, le=60)
    budget_yuan: int | None = Field(default=None, ge=1, le=100000)
    prefer_mild: bool = False
    late_check_in: bool = False


def venue_requirements(query):
    result = [f"{query.city} · {query.near}附近"]
    if query.max_walk_minutes is not None:
        result.append(f"步行 {query.max_walk_minutes} 分钟以内")
    if query.budget_yuan is not None:
        unit = "每晚" if query.kind == "hotel" else "人均"
        result.append(f"{unit} {query.budget_yuan} 元以内")
    if query.kind == "restaurant" and query.prefer_mild:
        result.append("口味清淡")
    if query.kind == "hotel" and query.late_check_in:
        result.append("需要晚到入住")
    return result


SEARCH_TOOL = {"type": "function", "function": {
    "name": "search_amap_restaurants",
    "description": "按用户条件用高德找餐厅。city 填明确的城市。near 填指定地址或地标，有步行要求时必填。max_walk_minutes 和 max_cost_yuan 分别填步行分钟上限和人均元上限。有人明确要求不辣或清淡时将 prefer_mild 设为 true。keyword 只填明确指定的菜系、餐厅类别或店名，可以省略。不要传人名、聊天原文、日期。",
    "parameters": RestaurantQuery.model_json_schema(),
}}


class RestaurantSearchError(Exception):
    pass


def clean(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def coordinates(value):
    if not isinstance(value, str):
        return None
    try:
        longitude, latitude = map(float, value.split(","))
    except ValueError:
        return None
    if -180 <= longitude <= 180 and -90 <= latitude <= 90:
        return f"{longitude:.6f},{latitude:.6f}"
    return None


def normalize(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def task_search_context(task):
    screens = (task.get("memory_context") or {}).get("screens", [])
    return normalize("\n".join([task["instruction"], *(item.get("message", "") for item in task["inputs"]),
                               *(block["text"] for screen in screens for block in screen["blocks"])]))


def find_choice(answer, choices):
    normalized = normalize(answer)
    number = re.fullmatch(r"(?:我?选\s*)?(?:第\s*)?([1-3一二三])\s*(?:家|号)?[。.!！]?", normalized)
    if number:
        index = "123一二三".index(number[1]) % 3
        return choices[index] if index < len(choices) else None
    name = normalized.strip("。.!！ ")
    spoken_choice = re.sub(r"^(?:我?选)\s*", "", name)
    matches = [choice for choice in choices if normalize(choice["name"]) in (name, spoken_choice)]
    return matches[0] if len(matches) == 1 else None


def choice_question(choices):
    lines = ["高德地图查到这些餐厅。请回复编号或店名，选好后再确认聚餐安排。"]
    for number, item in enumerate(choices, 1):
        lines.append(f"{number}. {item.name}")
        details = []
        if item.walk_seconds is not None:
            minutes = (item.walk_seconds + 59) // 60
            details.append(f"从集合点步行约 {minutes} 分钟" if minutes else "就在集合点旁")
        if item.cost_yuan is not None:
            details.append(f"参考人均 {item.cost_yuan:g} 元")
        if item.category:
            details.append(item.category)
        lines.append(" · ".join(details) if details else "符合所选区域的餐饮搜索")
        if item.address:
            lines.append(item.address)
    lines.append("菜品能否做成不辣、实时等位和订位情况，请向门店确认。")
    return "\n".join(lines)


def positive_number(value, upper):
    try:
        parsed = Decimal(str(value))
        if parsed.is_finite() and 0 < parsed <= upper:
            return float(parsed)
    except InvalidOperation:
        pass
    return None


class AmapRestaurantSearch:
    def __init__(self, key, transport=None):
        self.key = key
        self.transport = transport

    async def _request(self, client, path, **params):
        try:
            async with asyncio.timeout(5):
                response = await client.get(BASE_URL + path, params={"key": self.key, **params})
                response.raise_for_status()
                data = response.json()
            if isinstance(data, dict) and str(data.get("status")) == "1":
                return data
        except (TimeoutError, httpx.HTTPError, ValueError):
            pass
        raise RestaurantSearchError("高德地图暂时无法查询餐厅。你可以稍后重试，或告诉我已选定的餐厅。") from None

    @staticmethod
    def _rows(data, field):
        rows = data.get(field)
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    async def _origin(self, client, query):
        landmarks = self._rows(await self._request(client, "/v5/place/text", keywords=query.near,
            region=query.city, city_limit="true", page_size=15), "pois")
        address = normalize(query.near)
        matches = {coord for row in landmarks if address in (
            normalize(clean(row.get("name"), 120)), normalize(clean(row.get("address"), 120)),
        ) and (coord := coordinates(row.get("location")))}
        # Geocoding may fall back to a street center. Require a matching numbered address.
        if not matches and re.search(r"[0-9]+\s*(?:号|弄)", address):
            geocodes = self._rows(await self._request(client, "/v3/geocode/geo",
                address=query.near, city=query.city), "geocodes")
            matches = {coord for row in geocodes if row.get("level") in ("门牌号", "兴趣点")
                       and normalize(clean(row.get("formatted_address"), 160)).endswith(address)
                       and (coord := coordinates(row.get("location")))}
        if len(matches) != 1:
            raise RestaurantSearchError("高德地图未能唯一定位集合点。请补充区、完整地标名或街道门牌号。")
        return matches.pop()

    async def _walk(self, client, origin, destination):
        if origin == destination:
            return 0
        try:
            data = await self._request(client, "/v5/direction/walking", origin=origin, destination=destination,
                                       show_fields="cost")
            seconds = data["route"]["paths"][0]["cost"]["duration"]
            if re.fullmatch(r"[0-9]{1,6}", str(seconds)):
                return int(seconds)
        except (RestaurantSearchError, KeyError, IndexError, TypeError):
            pass
        return None

    async def search(self, query, *, client=None):
        if query.max_walk_minutes is not None and not query.near:
            raise RestaurantSearchError("想从哪个地址或地标出发？我需要用它来估算步行时间。")
        async with (nullcontext(client) if client is not None else httpx.AsyncClient(transport=self.transport, trust_env=False)) as client:
            origin = await self._origin(client, query) if query.near else None
            params = dict(region=query.city, city_limit="true", types="050000", page_size=25, show_fields="business")
            if query.keyword:
                params["keywords"] = query.keyword
            if origin:
                radius = min(6000, 120 * query.max_walk_minutes) if query.max_walk_minutes else 1500
                params.update(location=origin, radius=radius, sortrule="distance")
            path = "/v5/place/around" if origin else "/v5/place/text"
            rows = self._rows(await self._request(client, path, **params), "pois")
            if query.prefer_mild and not query.keyword:
                try:
                    preferred = self._rows(await self._request(client, path, keywords=_MILD_SEARCH_TERMS, **params), "pois")
                    rows = preferred[:12] + rows
                except RestaurantSearchError:
                    # Keep the ordinary nearby results if the cuisine search is unavailable.
                    pass
            candidates = {}
            for item in rows[:25]:
                ident, name = item.get("id"), clean(item.get("name"), 100)
                if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", ident) or not name:
                    continue
                if not clean(item.get("typecode"), 6).startswith("05"):
                    continue
                business = item.get("business")
                business = business if isinstance(business, dict) else {}
                category = clean(business.get("keytag"), 60) or clean(item.get("type"), 100).split(";")[-1][:60]
                if _DRINK_OR_DESSERT.search(category) and not _DRINK_OR_DESSERT.search(query.keyword or ""):
                    continue
                if query.prefer_mild and _SPICY_SPECIALTY.search(f"{name} {category}"):
                    continue
                cost = positive_number(business.get("cost"), 100000)
                if query.max_cost_yuan is not None and (cost is None or cost > query.max_cost_yuan):
                    continue
                restaurant = RestaurantChoice(id=ident, name=name, address=clean(item.get("address"), 120),
                    category=category, cost_yuan=cost, rating=positive_number(business.get("rating"), 5))
                candidates.setdefault(ident, (restaurant, coordinates(item.get("location"))))
            choices = [item for item, _ in candidates.values()]
            if origin:
                choices = await self._walk_choices(client, origin, candidates.values(), query.max_walk_minutes)
        return sorted(choices, key=lambda item: (query.prefer_mild and not _MILD_CATEGORY.search(f"{item.category} {item.name}"),
                                                item.walk_seconds if item.walk_seconds is not None else float("inf"),
                                                -(item.rating or 0)))[:MAX_CHOICES]

    async def _walk_choices(self, client, origin, candidates, max_walk_minutes):
        choices = []
        pool = list(candidates)[:12]
        for start in range(0, len(pool), 3):
            batch = [(item, location) for item, location in pool[start:start + 3] if location]
            routes = await asyncio.gather(*(self._walk(client, origin, location) for _, location in batch))
            for (item, _), seconds in zip(batch, routes):
                if max_walk_minutes is None or (seconds is not None and seconds <= max_walk_minutes * 60):
                    choices.append(item.model_copy(update={"walk_seconds": seconds}))
        return choices

    async def lodging(self, query, *, client):
        origin = await self._origin(client, query)
        radius = min(6000, 120 * query.max_walk_minutes) if query.max_walk_minutes else 1500
        rows = self._rows(await self._request(client, "/v5/place/around", region=query.city, city_limit="true",
            types="100000", location=origin, radius=radius, sortrule="distance", page_size=25, show_fields="business"), "pois")
        candidates = {}
        for row in rows:
            ident, name = row.get("id"), clean(row.get("name"), 100)
            address = clean(row.get("address"), 120)
            if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", ident) or not name:
                continue
            if not clean(row.get("typecode"), 6).startswith("10") or not address:
                continue
            business = row.get("business")
            business = business if isinstance(business, dict) else {}
            category = clean(row.get("type"), 100).split(";")[-1][:60]
            # Amap's business.cost is not a nightly rate for the chosen dates.
            item = RestaurantChoice(id=ident, name=name, address=address, category=category,
                                    rating=positive_number(business.get("rating"), 5))
            candidates.setdefault(ident, (item, coordinates(row.get("location"))))
        choices = await self._walk_choices(client, origin, candidates.values(), query.max_walk_minutes)
        return sorted(choices, key=lambda item: (
            item.walk_seconds if item.walk_seconds is not None else float("inf"), -(item.rating or 0)
        ))[:MAX_CHOICES]
