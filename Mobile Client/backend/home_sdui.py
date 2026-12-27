"""Backend AuraFlow SDUI home timeline generator, adaptive noise learning, and state manager.

Implements the card generation decision tree from:
- 关于首页卡片生成逻辑的一些想法.md
- auraflow_sdui.html

Strictly scoped to the Home module (SDUI v2.4.0) while integrating with real
user events (OCR/manual/calendar/location), decisions, live AMap weather/POIs,
per-user adaptive negative-feedback learning, and Cloud Agent works (Schedule,
Party, and Travel).
"""
from __future__ import annotations

import copy
from contextlib import closing
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .home_context import (
    CITIES,
    CITY_GAP_FALLBACKS,
    CITY_INDOOR_FALLBACKS,
    city_code_for_name,
    is_adverse_weather,
    weather_mode_from_snapshot,
)
from .home_timing import (
    ZONE,
    calendar_range_end,
    clock,
    duration_label,
    event_bounds,
    event_day,
    gap_duration_minutes,
    gap_subtitle,
    shift_schedule,
    timestamp,
)


PROTOCOL_VERSION = "2.4.0"
NOISE_THRESHOLD = 1.0

THEMES: dict[str, dict[str, Any]] = {
    "travel": {"hex": "#00E5FF", "alt": "#3B82F6", "rgb": "0, 229, 255", "label": "出行订票"},
    "dining": {"hex": "#FF914D", "alt": "#F43F5E", "rgb": "255, 145, 77", "label": "聚餐社交"},
    "shopping": {"hex": "#00E676", "alt": "#14B8A6", "rgb": "0, 230, 118", "label": "线下购物"},
    "explore": {"hex": "#C084FC", "alt": "#FBBF24", "rgb": "192, 132, 252", "label": "城市漫游"},
    "office": {"hex": "#818CF8", "alt": "#6366F1", "rgb": "129, 140, 248", "label": "事务日程"},
    "rest": {"hex": "#94A3B8", "alt": "#818CF8", "rgb": "148, 163, 184", "label": "静默放空"},
}

EXPLORE_PRESETS: dict[str, list[dict[str, Any]]] = {
    "sunny": [
        {
            "id": "sun_1",
            "title": "西岸滨江 · 落日微风 Citywalk",
            "duration": "2.5 小时 · 步行 3.2 km",
            "tag": "绝佳江景日落",
            "stops": [
                {"time": "14:30", "name": "龙美术馆江畔草坪", "dist": "起点", "note": "秋日微风草坪小憩"},
                {"time": "15:30", "name": "滑板公园沿江步道", "dist": "1.4 km", "note": "黄金光线拍照打卡"},
                {"time": "16:45", "name": "油罐艺术中心 · 落日露台", "dist": "1.8 km", "note": "看 17:12 橘色江面日落"},
            ],
        },
        {
            "id": "sun_2",
            "title": "衡复风貌区 · 梧桐光影漫游",
            "duration": "2.0 小时 · 步行 2.6 km",
            "tag": "文艺街区摄影",
            "stops": [
                {"time": "14:00", "name": "安福路独立买手街区", "dist": "起点", "note": "逛独立设计小店"},
                {"time": "15:00", "name": "武康路老洋房长廊", "dist": "1.1 km", "note": "梧桐斑驳光影散步"},
                {"time": "16:00", "name": "复兴公园 · 露天手冲摊", "dist": "1.5 km", "note": "听黑胶喝冰美式"},
            ],
        },
        {
            "id": "sun_3",
            "title": "苏河湾 · 工业遗迹与公园放空",
            "duration": "2.5 小时 · 步行 2.9 km",
            "tag": "人少静谧路线",
            "stops": [
                {"time": "14:30", "name": "慎余里红砖里弄", "dist": "起点", "note": "老建筑改造展厅"},
                {"time": "15:30", "name": "苏河湾万象天地绿地", "dist": "1.2 km", "note": "晒太阳放空 40 分钟"},
                {"time": "16:40", "name": "邮政博物馆河岸桥景", "dist": "1.7 km", "note": "远眺陆家嘴天际线"},
            ],
        },
    ],
    "rainy": [
        {
            "id": "rain_1",
            "title": "西岸美术馆特展 · 听雨手冲微行程",
            "duration": "2.5 小时 · 室内连廊直达",
            "tag": "全程不淋雨",
            "stops": [
                {"time": "14:00", "name": "西岸美术馆 · 蓬皮杜特展", "dist": "室内", "note": "免排队电子票直入"},
                {"time": "15:45", "name": "滨江玻璃房手冲咖啡馆", "dist": "步行 180m", "note": "窗边听雨品埃塞瑰夏"},
                {"time": "16:45", "name": "设计书店黑胶试听角", "dist": "同建筑", "note": "挑一本建筑画册"},
            ],
        },
        {
            "id": "rain_2",
            "title": "上生新所 · 茑屋书店与暖冬茶席",
            "duration": "2.2 小时 · 历史室内空间",
            "tag": "高分静谧治愈",
            "stops": [
                {"time": "14:30", "name": "哥伦比亚俱乐部 · 茑屋书店", "dist": "室内", "note": "百年壁炉旁阅读"},
                {"time": "15:40", "name": "中式现代茶室 · 碳焙乌龙", "dist": "步行 90m", "note": "雨天热茶配手作茶点"},
                {"time": "16:50", "name": "地下爵士黑胶体验廊", "dist": "室内", "note": "沉浸式试听 30 分钟"},
            ],
        },
        {
            "id": "rain_3",
            "title": "当代艺术博物馆 · 咖啡与胶片展",
            "duration": "2.5 小时 · 地铁直达",
            "tag": "小众灵感补给",
            "stops": [
                {"time": "14:00", "name": "PSA 当代艺术双年展", "dist": "室内", "note": "沉浸装置艺术空间"},
                {"time": "15:50", "name": "顶楼江景玻璃咖啡厅", "dist": "电梯直达", "note": "俯瞰雨雾黄浦江"},
                {"time": "16:50", "name": "艺术商店胶片周边区", "dist": "1F", "note": "挑一张限量版画"},
            ],
        },
    ],
}

DINING_FRIENDS = [
    {"name": "你·虹桥机场", "short": "你", "x": 40, "y": 96},
    {"name": "林溪·静安寺", "short": "林", "x": 142, "y": 40},
    {"name": "周明·陆家嘴", "short": "周", "x": 294, "y": 58},
    {"name": "陈默·徐家汇", "short": "陈", "x": 132, "y": 152},
]

DEFAULT_GAP_SPOTS = [
    {
        "time": "12:00",
        "title": "西岸美术馆特展",
        "subtitle": "步行 8m · 沉浸看展 1.5h",
        "durationMinutes": 90,
        "detail": "12:00 · 距离 650m · 蓬皮杜当代艺术展",
        "walkMinutes": 8,
        "distanceMeters": 650,
        "category": "美术馆",
        "source": "fallback",
    },
    {
        "time": "12:15",
        "title": "独立手冲咖啡馆",
        "subtitle": "静谧办公位 · 距出发顺路",
        "durationMinutes": 60,
        "detail": "12:15 · 距离 320m · 埃塞单品 + 安静电源位",
        "walkMinutes": 5,
        "distanceMeters": 320,
        "category": "咖啡厅",
        "source": "fallback",
    },
]

HOME_SDUI_SCHEMA = """
CREATE TABLE IF NOT EXISTS home_sdui_state (
 user_id TEXT PRIMARY KEY REFERENCES users(id),
 body TEXT NOT NULL,
 updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS home_feedback (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES users(id),
 card_id TEXT NOT NULL,
 source_event_id TEXT,
 action TEXT NOT NULL,
 reason TEXT NOT NULL,
 original_text TEXT NOT NULL,
 created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS home_confirmations (
 user_id TEXT NOT NULL REFERENCES users(id), scope TEXT NOT NULL, key TEXT NOT NULL,
 fingerprint TEXT NOT NULL, reply TEXT NOT NULL, PRIMARY KEY(user_id,scope,key)
);
CREATE TABLE IF NOT EXISTS home_noise_weights (
 user_id TEXT NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL,
 token TEXT NOT NULL,
 weight REAL NOT NULL DEFAULT 0.0,
 hits INTEGER NOT NULL DEFAULT 0,
 updated_at INTEGER NOT NULL,
 PRIMARY KEY(user_id, kind, token)
);
"""


def _default_travel_plans(direction: str = "outbound") -> list[dict[str, Any]]:
    if direction == "return":
        return [
            {
                "id": "mu5116", "carrier": "东航 MU5116", "mode": "flight", "modeText": "直飞 2h15m",
                "price": 960, "punctuality": 95, "dep": "12:40", "arr": "14:55",
                "depHub": "虹桥 T2", "arrHub": "首都 T2", "seat": "14A 靠窗", "gate": "C18",
                "note": "15:00前落地首都，从容衔接周日晚间休息",
            },
            {
                "id": "g18", "carrier": "复兴号 G18", "mode": "rail", "modeText": "高铁 4h22m",
                "price": 662, "punctuality": 99, "dep": "10:30", "arr": "14:52",
                "depHub": "上海虹桥", "arrHub": "北京南站", "seat": "06车 06F", "gate": "11B",
                "note": "高铁准点不惧晚秋华北阵风",
            },
            {
                "id": "ca1502", "carrier": "国航 CA1502", "mode": "flight", "modeText": "宽体 2h20m",
                "price": 1080, "punctuality": 92, "dep": "13:15", "arr": "15:35",
                "depHub": "虹桥 T2", "arrHub": "首都 T3", "seat": "35A 靠窗", "gate": "B09",
                "note": "午后从容退房前往机场",
            },
        ]
    return [
        {
            "id": "mu5102", "carrier": "东航 MU5102", "mode": "flight", "modeText": "直飞 2h15m",
            "price": 980, "punctuality": 96, "dep": "14:30", "arr": "16:45",
            "depHub": "首都 T2", "arrHub": "虹桥 T2", "seat": "14A 靠窗", "gate": "B24",
            "note": "降落虹桥距市区最近，AI 匹配靠窗静谧位",
        },
        {
            "id": "g14", "carrier": "复兴号 G14", "mode": "rail", "modeText": "高铁 4h18m",
            "price": 662, "punctuality": 99, "dep": "12:00", "arr": "16:18",
            "depHub": "北京南站", "arrHub": "上海虹桥", "seat": "05车 08F", "gate": "14A",
            "note": "准点率 99%，全程不断网适合途中处理邮件",
        },
        {
            "id": "ca1519", "carrier": "国航 CA1519", "mode": "flight", "modeText": "宽体 2h20m",
            "price": 1120, "punctuality": 93, "dep": "14:00", "arr": "16:20",
            "depHub": "首都 T3", "arrHub": "虹桥 T2", "seat": "32A 靠窗", "gate": "C11",
            "note": "空客 A350 宽体客机，落地时间更从容",
        },
    ]


def _default_dining_plans() -> list[dict[str, Any]]:
    return [
        {
            "id": "luyuan", "name": "鹿园 · 外滩店", "match": 96, "price": 320,
            "queue": "包厢免排队", "room": "B08 江景包厢", "address": "黄浦区中山东一路 18 号",
            "avgCommute": 26, "target": {"x": 244, "y": 84}, "commutes": [38, 19, 14, 33],
            "note": "四方地理重心最优解，已预留江景包厢",
        },
        {
            "id": "yongfu", "name": "甬府小鲜 · 静安", "match": 92, "price": 260,
            "queue": "需等 15m", "room": "A04 雅致卡座", "address": "静安区南京西路 1266 号",
            "avgCommute": 24, "target": {"x": 164, "y": 78}, "commutes": [28, 8, 30, 29],
            "note": "距恒隆广场步行 5 分钟，顺路后续采购",
        },
        {
            "id": "fuhehui", "name": "福和慧 · 愚园路", "match": 89, "price": 480,
            "queue": "米其林私密", "room": "禅意 3 号厅", "address": "长宁区愚园路 1037 号",
            "avgCommute": 29, "target": {"x": 118, "y": 92}, "commutes": [22, 16, 46, 31],
            "note": "离虹桥机场更近，商务宴请静谧度满分",
        },
    ]


def _default_shopping_price_history() -> list[dict[str, Any]]:
    return [
        {"date": "10/28", "price": 380, "tag": "日常原价"},
        {"date": "11/03", "price": 368, "tag": "小幅回落"},
        {"date": "11/11", "price": 315, "tag": "双11史低"},
        {"date": "11/16", "price": 352, "tag": "节后回调"},
        {"date": "今日", "price": 328, "tag": "叠券到手 · 推荐入手"},
    ]


def _default_shopping_checklist() -> list[dict[str, Any]]:
    return [
        {"id": "c1", "floor": "B1", "name": "B1 焦糖蝴蝶酥礼盒", "price": "¥268", "save": "省¥40", "done": False},
        {"id": "c2", "floor": "L2", "name": "L2 乌木雪松香氛", "price": "¥980", "save": "省¥220", "done": False},
        {"id": "c3", "floor": "L3", "name": "L3 限定纪念随行杯", "price": "¥320", "save": "省¥80", "done": False},
    ]


def showcase_template() -> dict[str, Any]:
    """Full AuraFlow multi-scenario showcase matching auraflow_sdui.html."""
    return {
        "archivedEvents": [
            {
                "id": "evt_arch_01",
                "time": "09:00",
                "endTime": "09:45",
                "title": "项目晨会同步",
                "lifecycleStage": "ARCHIVED",
                "summary": "已确认 Q4 发布节点与设计评审清单，纪要已自动归档至云端。",
            }
        ],
        "events": [
            {
                "id": "evt_morning_prep",
                "category": "OFFICE",
                "themeKey": "office",
                "lifecycleStage": "CONFIRMED",
                "time": "10:30",
                "durationMinutes": 30,
                "title": "行前简报 · 客户端需求对齐",
                "subtitle": "线上腾讯会议 · 30m 速会",
                "badge": "已就绪",
                "reminderStrip": {
                    "text": "带好演示稿与 Type-C 转接头 · 距开会 15m",
                    "dismissed": False,
                },
                "connectorToNext": {
                    "connectorState": "GAP_SUGGESTION",
                    "gapHours": "3.5h",
                    "label": "空档 3.5h · 附近补白 ✦",
                    "gapSpots": copy.deepcopy(DEFAULT_GAP_SPOTS),
                },
                "entities": ["10:30 速会", "30分钟", "已同步会议纪要模板"],
                "detailBlocks": ["SUMMARY_CARD", "MEETING_CHECKLIST"],
                "notes": [
                    {"text": "核对 SDUI 原子组件 JSON 规范", "done": True},
                    {"text": "同步上海客户演示环境地址", "done": False},
                ],
            },
            {
                "id": "evt_travel_outbound",
                "category": "TRAVEL",
                "themeKey": "travel",
                "direction": "outbound",
                "lifecycleStage": "PROPOSAL",
                "time": "14:30",
                "title": "北京 → 上海 · 差旅出行",
                "subtitle": "待拍板 · 推荐 3 套出行方案",
                "badge": "待拍板",
                "reminderStrip": {
                    "text": "上海小雨 14°C · 建议带伞 / 身份证 · 距值机截止 1h",
                    "dismissed": False,
                },
                "connectorToNext": {
                    "connectorState": "CONFLICT_DASHED",
                    "label": "打车约 55m · 衔接紧张",
                    "actionLabel": "一键顺延 30m",
                },
                "entities": ["北京→上海", "今日 14:30", "靠窗偏好", "准点率优先"],
                "selectedPlanIdx": 0,
                "plans": _default_travel_plans("outbound"),
                "detailBlocks": ["MAP_D3_CORRIDOR", "PLAN_DECK_SELECTOR", "ACTION_SLIDE_BAR"],
            },
            {
                "id": "evt_dining_bund",
                "category": "DINING",
                "themeKey": "dining",
                "lifecycleStage": "PROPOSAL",
                "time": "18:00",
                "title": "外滩 · 鹿园晚宴（4人）",
                "subtitle": "群聊捕获 · 4人等时圈最优解",
                "badge": "待拍板",
                "connectorToNext": {
                    "connectorState": "NORMAL_SOLID",
                    "label": "行程充裕",
                },
                "entities": ["4人聚餐", "分散在4个区", "静谧包厢", "免长排队"],
                "selectedPlanIdx": 0,
                "plans": _default_dining_plans(),
                "detailBlocks": ["MAP_DINING_ISOCHRONE", "PLAN_DECK_SELECTOR", "ACTION_SLIDE_BAR"],
            },
            {
                "id": "evt_shopping_plaza66",
                "category": "SHOPPING",
                "themeKey": "shopping",
                "lifecycleStage": "PROPOSAL",
                "time": "20:00",
                "title": "恒隆广场 · 伴手礼采购",
                "subtitle": "已比价省 ¥340 · 3件现货清单",
                "badge": "0/3",
                "connectorToNext": None,
                "entities": ["恒隆广场", "3件现货", "已寻2张满减券", "当前近史低"],
                "priceHistory": _default_shopping_price_history(),
                "checklist": _default_shopping_checklist(),
                "detailBlocks": ["CHART_PRICE_TREND", "MAP_INDOOR_ROUTE", "INTERACTIVE_CHECKLIST", "ACTION_SLIDE_BAR"],
            },
        ],
        "crossDayRelay": {
            "id": "evt_travel_return",
            "category": "TRAVEL",
            "themeKey": "travel",
            "direction": "return",
            "lifecycleStage": "PROPOSAL",
            "time": "周日 15:00",
            "relativeDayHint": "周日",
            "title": "上海 → 北京 · 返程提案",
            "subtitle": "未订票（提前48h唤醒）",
            "badge": "未订票",
            "entities": ["周日返程", "上海→北京", "16点前抵京", "往返联动"],
            "selectedPlanIdx": 0,
            "plans": _default_travel_plans("return"),
            "detailBlocks": ["MAP_D3_CORRIDOR", "PLAN_DECK_SELECTOR", "ACTION_SLIDE_BAR"],
        },
    }


def default_user_state() -> dict[str, Any]:
    return {
        "dayModeOverride": "AUTO",  # AUTO | ACTIVE_TIMELINE | EMPTY_EXPLORE | REST_MODE
        "weatherMode": "sunny",     # sunny | rainy
        "exploreIndex": 0,
        "showcaseMode": False,
        "adoptedEvents": [],
        "cardOverrides": {},
        "dismissedIds": [],
        "simulatedJoke": False,
        "simulatedAlertCardId": None,
        "simulatedSmsTicket": False,
    }


def ensure_schema(conn) -> None:
    conn.executescript(HOME_SDUI_SCHEMA)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(home_feedback)")}
    if "source_chat_id" not in columns:
        conn.execute("ALTER TABLE home_feedback ADD COLUMN source_chat_id TEXT")
    if "sender" not in columns:
        conn.execute("ALTER TABLE home_feedback ADD COLUMN sender TEXT")


def load_user_state(conn, user_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT body FROM home_sdui_state WHERE user_id=?", (user_id,)).fetchone()
    base = default_user_state()
    if row:
        try:
            saved = json.loads(row["body"])
            if isinstance(saved, dict):
                base.update(saved)
        except ValueError:
            pass
    return base


def save_user_state(conn, user_id: str, state: dict[str, Any]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO home_sdui_state VALUES (?,?,?)",
        (user_id, json.dumps(state, ensure_ascii=False), int(time.time())),
    )


# =============================================================================
# ADAPTIVE NEGATIVE-FEEDBACK LEARNING MODEL (Per-User SQLite Noise Scoring)
# =============================================================================

_NOISE_TIME_STRIP = re.compile(
    r"(?:今天|今日|今晚|明天|明早|明日|后天|(?:下|本|这)?周[一二三四五六日天]|上午|下午|晚上|凌晨|"
    r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}月\d{1,2}日|\d{1,2}:\d{2}|\d{1,2}点(?:半|\d{1,2}分)?)"
)
_NOISE_FILLER_STRIP = re.compile(r"^[走哎喂嘿哈呵嗯哦啊呀吧呢嘛，,。.!！?？\s]+|[哈呵嗯哦啊呀吧呢嘛，,。.!！?？\s]+$")
_NOISE_SEGMENT_SPLIT = re.compile(r"[，,。.!！?？；;：:\s/\\|()（）【】\[\]「」\"'~～]+")
_PROTECTED_SCHEDULE_WORDS = frozenset({
    "出差", "开会", "会议", "晨会", "聚餐", "聚会", "吃饭", "晚宴", "航班", "高铁",
    "火车", "机票", "车票", "酒店", "住宿", "评审", "答辩", "面试", "体检", "提醒",
    "预约", "出发", "抵达", "返程", "买票", "订座", "购物", "看展", "散步",
    "北京", "上海", "杭州", "苏州", "成都", "广州", "深圳", "机场", "高铁站", "火车站",
})


def extract_event_chat_meta(event: dict[str, Any]) -> tuple[str | None, str | None]:
    """Extract (source_chat_id, primary_sender) from structured capture screen if available."""
    screen = (event.get("payload") or {}).get("screen") or {}
    if not isinstance(screen, dict):
        return None, None
    chat_id = screen.get("page_title") or screen.get("session_id")
    if isinstance(chat_id, str):
        chat_id = chat_id.strip()[:120] or None
    else:
        chat_id = None
    sender = None
    for block in screen.get("blocks") or []:
        sp = block.get("speaker") if isinstance(block, dict) else None
        if isinstance(sp, str) and sp.strip():
            sender = sp.strip()[:60]
            break
    return chat_id, sender


def extract_noise_keywords(text: str) -> list[str]:
    """Extract discriminative noise phrases without poisoning genuine schedule words."""
    if not text:
        return []
    stripped = _NOISE_TIME_STRIP.sub(" ", text)
    tokens: list[str] = []
    seen: set[str] = set()

    def add(tok: str) -> None:
        cleaned = _NOISE_FILLER_STRIP.sub("", tok).strip().lower()
        if len(cleaned) < 2 or len(cleaned) > 16:
            return
        if cleaned in _PROTECTED_SCHEDULE_WORDS or cleaned in seen:
            return
        if cleaned.isdigit():
            return
        seen.add(cleaned)
        tokens.append(cleaned)

    for seg in _NOISE_SEGMENT_SPLIT.split(stripped):
        seg = _NOISE_FILLER_STRIP.sub("", seg).strip()
        if not seg:
            continue
        if 2 <= len(seg) <= 12:
            add(seg)
        # Extract meaningful sub-phrases (length 3-6) for robust fuzzy repeat matching
        if len(seg) >= 4:
            add(seg[:3])
            add(seg[-3:])
            if len(seg) >= 6:
                add(seg[:4])
                add(seg[-4:])
    return tokens[:6]


def _weight_deltas(original_text: str, source_chat_id: str | None, sender: str | None, reason: str) -> list[tuple[str, str, float]]:
    deltas: list[tuple[str, str, float]] = []
    joke_boost = 0.08 if any(k in (reason or "").lower() for k in ("joke", "noise", "chitchat", "swipe", "not_my")) else 0.0
    if source_chat_id and source_chat_id.strip():
        deltas.append(("chat", source_chat_id.strip()[:120], 0.55))
    if sender and sender.strip():
        deltas.append(("sender", sender.strip()[:60], 0.45))
    keywords = extract_noise_keywords(original_text)
    for idx, kw in enumerate(keywords):
        base = 0.65 if idx == 0 else 0.50
        deltas.append(("keyword", kw, round(base + joke_boost, 2)))
    return deltas


def apply_noise_learning(
    conn,
    user_id: str,
    original_text: str,
    *,
    source_chat_id: str | None = None,
    sender: str | None = None,
    reason: str = "",
    sign: int = 1,
) -> None:
    """Increment (sign=1) or revert (sign=-1) per-user negative-feedback weights in SQLite."""
    now_ts = int(time.time())
    for kind, token, delta in _weight_deltas(original_text, source_chat_id, sender, reason):
        row = conn.execute(
            "SELECT weight, hits FROM home_noise_weights WHERE user_id=? AND kind=? AND token=?",
            (user_id, kind, token),
        ).fetchone()
        if sign > 0:
            new_weight = min(3.0, round((float(row["weight"]) if row else 0.0) + delta, 3))
            new_hits = (int(row["hits"]) if row else 0) + 1
            conn.execute(
                "INSERT OR REPLACE INTO home_noise_weights(user_id,kind,token,weight,hits,updated_at) VALUES(?,?,?,?,?,?)",
                (user_id, kind, token, new_weight, new_hits, now_ts),
            )
        elif row is not None:
            new_weight = round(float(row["weight"]) - delta, 3)
            new_hits = int(row["hits"]) - 1
            if new_hits <= 0 or new_weight <= 0.01:
                conn.execute(
                    "DELETE FROM home_noise_weights WHERE user_id=? AND kind=? AND token=?",
                    (user_id, kind, token),
                )
            else:
                conn.execute(
                    "UPDATE home_noise_weights SET weight=?, hits=?, updated_at=? WHERE user_id=? AND kind=? AND token=?",
                    (new_weight, new_hits, now_ts, user_id, kind, token),
                )


def load_noise_weights(conn, user_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT kind, token, weight, hits, updated_at FROM home_noise_weights WHERE user_id=? ORDER BY weight DESC, hits DESC, token ASC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def score_noise_for_card(
    weights: list[dict[str, Any]],
    card: dict[str, Any],
    *,
    chat_id: str | None = None,
    sender: str | None = None,
) -> tuple[float, list[str]]:
    """Score whether an unconfirmed chat PROPOSAL card should be actively suppressed."""
    if not weights:
        return 0.0, []
    if card.get("lifecycleStage") != "PROPOSAL" or card.get("sourceWorkId"):
        return 0.0, []
    if card.get("subtitle") == "系统日历":
        return 0.0, []
    text_lower = (card.get("originalText") or card.get("title") or "").lower()
    total = 0.0
    matched: list[str] = []
    for row in weights:
        kind, token, w = row["kind"], row["token"], float(row["weight"])
        if kind == "chat" and chat_id and chat_id.strip() == token:
            total += w
            matched.append(f"chat:{token}")
        elif kind == "sender" and sender and sender.strip() == token:
            total += w
            matched.append(f"sender:{token}")
        elif kind == "keyword" and token and token in text_lower:
            total += w
            matched.append(f"keyword:{token}")
    return round(total, 3), matched


def compute_learning_stats(conn, user_id: str, *, suppressed_active_count: int = 0) -> dict[str, Any]:
    """Build camelCase adaptive negative-feedback stats shared by Android & Web Studio."""
    fb_rows = conn.execute(
        "SELECT id, card_id, source_event_id, source_chat_id, sender, action, reason, original_text, created_at "
        "FROM home_feedback WHERE user_id=? ORDER BY created_at DESC LIMIT 20",
        (user_id,),
    ).fetchall()
    total_row = conn.execute("SELECT COUNT(*) AS cnt FROM home_feedback WHERE user_id=?", (user_id,)).fetchone()
    total_dismissed = int(total_row["cnt"]) if total_row else 0
    weights = load_noise_weights(conn, user_id)
    rules = [
        {
            "pattern": r["token"],
            "kind": r["kind"],
            "weight": round(float(r["weight"]), 2),
            "hits": int(r["hits"]),
        }
        for r in weights[:25]
    ]
    suppressed_patterns_count = sum(1 for r in weights if float(r["weight"]) >= 0.5)
    precision_gain = min(35.0, round(suppressed_patterns_count * 3.2 + suppressed_active_count * 6.5, 1)) if total_dismissed else 0.0
    recent = [
        {
            "id": r["id"],
            "cardId": r["card_id"],
            "sourceEventId": r["source_event_id"],
            "sourceChatId": r["source_chat_id"],
            "sender": r["sender"],
            "reason": r["reason"],
            "originalText": r["original_text"],
            "createdAt": int(r["created_at"]),
        }
        for r in fb_rows
    ]
    return {
        "totalDismissed": total_dismissed,
        "suppressedPatternsCount": suppressed_patterns_count,
        "suppressedActiveCardsCount": suppressed_active_count,
        "precisionGainPct": precision_gain,
        "noiseThreshold": NOISE_THRESHOLD,
        "rules": rules,
        "recentFeedback": recent,
    }


def reset_learning_stats(conn, user_id: str) -> dict[str, Any]:
    conn.execute("DELETE FROM home_noise_weights WHERE user_id=?", (user_id,))
    conn.execute("DELETE FROM home_feedback WHERE user_id=?", (user_id,))
    return compute_learning_stats(conn, user_id, suppressed_active_count=0)


# =============================================================================
# DETERMINISTIC DECISION TREE: 事件 = 类别 + 状态
# =============================================================================

_TRAVEL_RE = re.compile(r"机票|航班|飞|高铁|火车|动车|车票|出差|差旅|机场|航站楼|登机|值机|返程|火车站|MU\d+|CA\d+|G\d+")
_DINING_RE = re.compile(r"聚餐|聚会|晚宴|吃饭|餐厅|火锅|烧烤|包厢|订座|排号|约饭|生日|咖啡|茶室|饭局|干饭")
_SHOPPING_RE = re.compile(r"买|购物|商场|伴手礼|礼盒|香氛|领券|满减|比价|下单|现货|恒隆|万象|百货|免税|逛街")
_EXPLORE_RE = re.compile(r"逛逛|citywalk|散步|看展|美术馆|公园|落日|漫游|博物馆|书店|打卡|徒步|西湖|平江路", re.IGNORECASE)
_OUTDOOR_RE = re.compile(r"西湖|公园|滨江|徒步|露营|户外|植物园|动物园|爬山|游船|外滩|citywalk|骑行|草坪|景区|古镇|平江路|步道", re.IGNORECASE)
_CONFIRMED_RE = re.compile(r"已出票|出票成功|航旅纵横|登机口|座位|已订座|包厢号|已预订|已确认|已领券|已预约|已购票|\d+车\s*\d+[A-F]|GATE|SEAT", re.IGNORECASE)
_LEADING_CANCELLATION = re.compile(r"(?:^取消(?:今天|明天|后天|周[一二三四五六日天])|(?<!不)(?<!别)(?<!能)(?:已经取消|已取消|先取消|取消了|取消吧|取消掉)[哈吧了哦呀]?(?=[\s。！!，,；;]|$))")
_ALERT_RE = re.compile(r"延误|暴雨|台风|停运|取消|闭店|歇业|雷雨|改签|预警|临时改期")
_JOKE_RE = re.compile(r"巴黎.*咖啡|去火星|去月球|开玩笑|哈哈|飞.*喝咖啡|说走就走.*南极")
_RETURN_RE = re.compile(r"(周[一二三四五六日天]|明天|后天).*回|返程|往返")
_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)")
_CN_TIME_RE = re.compile(r"(上午|下午|晚上|明早|今晚)?(\d{1,2})点(?:(\d{1,2})分|半)?")


def classify_category(text: str, subagent_id: str | None = None) -> tuple[str, str]:
    if subagent_id == "party":
        return "DINING", "dining"
    if subagent_id == "travel":
        return "TRAVEL", "travel"
    if _TRAVEL_RE.search(text) or _RETURN_LEG.search(text):
        return "TRAVEL", "travel"
    if _DINING_RE.search(text):
        return "DINING", "dining"
    if _SHOPPING_RE.search(text):
        return "SHOPPING", "shopping"
    if _EXPLORE_RE.search(text):
        return "EXPLORE", "explore"
    return "OFFICE", "office"


def extract_time_minutes(text: str, iso_time: str | None = None, default_minutes: int = 14 * 60) -> tuple[str, int]:
    if stamp := timestamp(iso_time):
        local = stamp.astimezone(ZONE)
        return local.strftime("%H:%M"), local.hour * 60 + local.minute
    m = _TIME_RE.search(text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        return f"{h:02d}:{mi:02d}", h * 60 + mi
    m2 = _CN_TIME_RE.search(text)
    if m2:
        period, h_str, min_str = m2.group(1), m2.group(2), m2.group(3)
        h = int(h_str)
        if period in ("下午", "晚上", "今晚") and h < 12:
            h += 12
        mi = 30 if "半" in m2.group(0) else (int(min_str) if min_str else 0)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}", h * 60 + mi
    return f"{default_minutes // 60:02d}:{default_minutes % 60:02d}", default_minutes


def _short_title(text: str, category: str) -> str:
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), text.strip())
    cleaned = re.sub(r"^\{.*\}$", "", first_line).strip()
    if not cleaned:
        return {"TRAVEL": "差旅出行", "DINING": "聚餐安排", "SHOPPING": "购物清单", "EXPLORE": "城市漫游"}.get(category, "待办日程")
    return cleaned if len(cleaned) <= 22 else cleaned[:21] + "…"


_SERVICE_RE = re.compile(r"(?<![A-Z0-9])(?:[A-Z]{2}|[GDC])\d{2,5}(?![A-Z0-9])", re.I)
_TICKET_RE = re.compile(r"已出票|出票成功|已购票")
_SCHEDULE_RE = re.compile(r"会议|开会|晨会|面试|评审|上课|讨论|提醒|预约|截止|待办")
_RETURN_LEG = re.compile(r"((?:(?:下|本|这)?周[一二三四五六日天]|明天|后天)(?:\s*\d{1,2}:\d{2})?)\s*(?:回|返)")
_SCREEN_REF_RE = re.compile(r"^(scr_[A-Za-z0-9_-]+)(?::|$)")


def _starts_with_cancellation(event):
    payload = event["payload"]
    lines = payload["text"].strip().splitlines()
    if not lines:
        return False
    first = lines[0].strip()
    if _LEADING_CANCELLATION.search(first):
        return True
    if len(lines) < 2 or not first.endswith("先") or not lines[1].strip().startswith("取消"):
        return False
    blocks = (payload.get("screen") or {}).get("blocks", [])
    if len(blocks) >= 2:
        lead, continuation = blocks[:2]
        if (lead.get("speaker"), lead.get("message_at")) != (continuation.get("speaker"), continuation.get("message_at")):
            return False
    return bool(_LEADING_CANCELLATION.search(first + lines[1].strip()))


def _build_card_from_event(event: dict[str, Any]) -> dict[str, Any] | None:
    text = event["payload"]["text"].strip()
    source = event.get("source_kind")
    at = event.get("occurred_at")
    if (source == "screenshot_ocr" and event.get("event_type") == "message" and not at
            and _starts_with_cancellation(event)):
        return None
    category, theme = classify_category(text)
    if source == "location" or (category == "OFFICE" and not at and
            event.get("event_type") != "schedule" and not (_SCHEDULE_RE.search(text) or _TIME_RE.search(text) or _CN_TIME_RE.search(text))):
        return None
    captured = event.get("captured_at")
    end = event.get("ended_at")
    if end is None and source == "calendar":
        end = calendar_range_end(at, text)
    time_str, minutes = extract_time_minutes(text, at)
    all_day = bool(event.get("all_day"))
    if all_day:
        time_str, minutes = "全天", 0
    elif not (at or _TIME_RE.search(text) or _CN_TIME_RE.search(text)):
        time_str, minutes = "待定", 24 * 60
    source_label = {"calendar": "系统日历", "screenshot_ocr": "截图识别"}.get(source, "手动记录")
    joke = bool(_JOKE_RE.search(text))
    confirmed = not joke and (bool(_CONFIRMED_RE.search(text)) or source == "calendar" or (event.get("event_type") == "schedule" and at is not None))
    chat_id, sender = extract_event_chat_meta(event)
    inferred_city = next((name for name in CITIES.values() if name in text), None)
    return {
        "id": f"evt_{event['event_id']}", "sourceEventId": event["event_id"],
        "sourceEventRevision": event["revision"],
        "sourceChatId": chat_id, "sender": sender,
        "category": category, "themeKey": theme, "isMisjudgment": joke,
        "isOutdoor": bool(category == "EXPLORE" or _OUTDOOR_RE.search(text)),
        "city": inferred_city,
        "lifecycleStage": "CONFIRMED" if confirmed else "PROPOSAL",
        "badge": "已出票" if confirmed and _TICKET_RE.search(text) else "已确认" if confirmed else "待确认",
        "time": time_str, "_sortMin": minutes, "scheduledAt": at, "endsAt": end,
        "allDay": all_day, "capturedAt": captured,
        "title": _short_title(text, category), "originalText": text, "subtitle": source_label,
        "entities": [source_label], "detailBlocks": ["SOURCE_DETAIL"],
        "hasAlert": bool(_ALERT_RE.search(text)),
        "reminderStrip": {"text": "出发前核对证件与车次", "dismissed": False} if category == "TRAVEL" else None,
    }


def _return_leg(card: dict[str, Any]) -> dict[str, Any] | None:
    match = _RETURN_LEG.search(card["originalText"])
    if card["category"] != "TRAVEL" or not match:
        return None
    return {**card, "id": card["id"] + "_return", "direction": "return",
            "title": "返程安排", "time": match[1], "relativeDayHint": match[1],
            "scheduledAt": None, "endsAt": None, "allDay": False, "ticketSourceEventId": None,
            "lifecycleStage": "PROPOSAL", "badge": "待确认", "detailBlocks": ["SOURCE_DETAIL"]}


def _link_ticket_receipts(cards):
    itineraries = [c for c in cards if c["category"] == "TRAVEL"
                   and c["badge"] != "已出票" and not c["isMisjudgment"]]
    linked = set()
    today = datetime.now(ZONE).date()
    receipts = [c for c in cards if c["category"] == "TRAVEL" and c["badge"] == "已出票"]
    for receipt in receipts:
        services = {number.upper() for number in _SERVICE_RE.findall(receipt["originalText"])}
        captured = timestamp(receipt.get("capturedAt"))
        if not services or captured is None:
            continue
        receipt_day = captured.astimezone(ZONE).date()
        candidates = [c for c in itineraries if (stamp := timestamp(c.get("capturedAt")))
                      and stamp.astimezone(ZONE).date() == receipt_day
                      and services.intersection(n.upper() for n in _SERVICE_RE.findall(c["originalText"]))]
        if receipt.get("scheduledAt"):
            candidates = [c for c in candidates if event_day(c, today) == event_day(receipt, today)]
        if len(candidates) == 1:
            target = candidates[0]
            target.update(lifecycleStage="CONFIRMED", badge="已出票")
            target.setdefault("ticketSourceEventId", receipt["sourceEventId"])
            linked.add(receipt["id"])
    return [c for c in cards if c["id"] not in linked]


# =============================================================================
# CLOUD AGENT CONSUMED-SOURCE COLLECTION (Fixes v0.4.24 Duplicate Pending Clue Bug)
# =============================================================================

def _extract_screen_ids(obj: Any) -> set[str]:
    """Recursively gather all Cloud Agent screen IDs (scr_*) cited in state/memories."""
    screens: set[str] = set()
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            m = _SCREEN_REF_RE.match(cur)
            if m:
                screens.add(m.group(1))
        elif isinstance(cur, dict):
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return screens


def _extract_source_event_ids(obj: Any) -> set[str]:
    """Collect any direct mobile source_event_ids explicitly recorded in agent state."""
    ids: set[str] = set()
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for key, val in cur.items():
                if key in ("source_event_ids", "sourceEventIds") and isinstance(val, list):
                    ids.update(str(x) for x in val if isinstance(x, str) and x)
                elif key in ("source_event_id", "sourceEventId") and isinstance(val, str) and val:
                    ids.add(val)
                else:
                    stack.append(val)
        elif isinstance(cur, list):
            stack.extend(cur)
    return ids


def _mobile_sources_for_screens(store, work_id: str, screen_ids: set[str]) -> set[tuple[str, int]]:
    if not screen_ids:
        return set()
    try:
        rows = store.db.execute(
            "SELECT event_id, revision, screen_id FROM mobile_evidence WHERE work_id=?",
            (work_id,),
        ).fetchall()
    except Exception:
        return set()
    return {(row["event_id"], int(row["revision"])) for row in rows if row["screen_id"] in screen_ids}


def _committed_work_sources(store, work_id: str, state: dict[str, Any]) -> tuple[set[tuple[str, int]], set[str]]:
    """Collect EVERY (event_id, revision) consumed by a confirmed work across all committed versions."""
    screen_ids = _extract_screen_ids(state)
    direct_event_ids = _extract_source_event_ids(state)
    try:
        mem_rows = store.db.execute(
            "SELECT state, task_id FROM memories WHERE work_id=?",
            (work_id,),
        ).fetchall()
    except Exception:
        mem_rows = []
    committed_task_ids: set[str] = set()
    for row in mem_rows:
        if row["task_id"]:
            committed_task_ids.add(row["task_id"])
        try:
            mem_state = json.loads(row["state"])
            screen_ids.update(_extract_screen_ids(mem_state))
            direct_event_ids.update(_extract_source_event_ids(mem_state))
        except (TypeError, ValueError):
            pass
    for tid in committed_task_ids:
        try:
            t_row = store.db.execute("SELECT screen_ids FROM tasks WHERE id=?", (tid,)).fetchone()
            if t_row and t_row["screen_ids"]:
                for sid in json.loads(t_row["screen_ids"]):
                    if isinstance(sid, str) and sid.startswith("scr_"):
                        screen_ids.add(sid)
        except Exception:
            pass
    return _mobile_sources_for_screens(store, work_id, screen_ids), direct_event_ids


def _normalize_deep_link(link: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(link, dict):
        return None
    uri = str(link.get("uri") or "").strip()
    fallback = str(link.get("fallbackUrl") or link.get("fallback_url") or "").strip()
    label = str(link.get("label") or "").strip()
    kind = str(link.get("type") or "").strip()
    allowed = ("androidamap://", "geo:", "https://", "http://", "content://", "/")
    if not kind or not label:
        return None
    if uri and not uri.startswith(allowed):
        return None
    if fallback and not fallback.startswith(allowed):
        fallback = ""
    if not uri and not fallback:
        return None
    return {"type": kind, "label": label[:60], "uri": uri or fallback, "fallbackUrl": fallback}


def _map_travel_work(
    work: dict[str, Any],
    trip: dict[str, Any],
    version: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    """Map Cloud Agent TravelAgent (`work.state['trip']`) into AuraFlow multi-day cards + cross-day relay."""
    wid = work["id"]
    group_id = f"trip_work_{wid}"
    active: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []
    disruptions = {
        d.get("affected_item_id"): d
        for d in (trip.get("disruptions") or [])
        if isinstance(d, dict) and d.get("affected_item_id")
    }
    weather_brief = trip.get("weather_brief") if isinstance(trip.get("weather_brief"), dict) else {}
    raw_checklist = [c for c in (trip.get("checklist") or []) if isinstance(c, dict)]
    raw_links = [l for l in (trip.get("deep_links") or []) if isinstance(l, dict)]

    def links_for(target_id: str) -> list[dict[str, Any]]:
        out = []
        for link in raw_links:
            if link.get("target_id") in (target_id, None, ""):
                norm = _normalize_deep_link(link)
                if norm:
                    out.append(norm)
        return out

    prep_labels = [str(c.get("label") or "").strip() for c in raw_checklist if not c.get("checked") and c.get("label")]
    outbound_card = None
    return_card = None

    # 1. Legs (outbound / intercity / return)
    for leg in (trip.get("legs") or []):
        if not isinstance(leg, dict):
            continue
        lid = str(leg.get("id") or uuid4().hex[:8])
        origin_city = leg.get("origin_city") or ""
        dest_city = leg.get("destination_city") or ""
        origin_st = leg.get("origin_station") or origin_city
        dest_st = leg.get("destination_station") or dest_city
        service_no = leg.get("service_no") or ""
        carrier = leg.get("carrier") or ""
        direction = leg.get("direction") or "outbound"
        at_iso = leg.get("depart_at")
        arr_iso = leg.get("arrive_at")
        time_str, sort_min = extract_time_minutes(service_no, at_iso, default_minutes=10 * 60)
        route_label = " → ".join(filter(None, (origin_city or origin_st, dest_city or dest_st)))
        title = " · ".join(filter(None, (route_label, service_no or carrier))) or work["title"]
        station_route = " → ".join(filter(None, (origin_st, dest_st)))
        subtitle = " · ".join(filter(None, (station_route, leg.get("seat"), leg.get("gate_or_platform")))) or work["title"]
        status = leg.get("status") or "planned"
        disruption = disruptions.get(lid)
        dest_weather = weather_brief.get(dest_city) if dest_city else None
        weather_hint = ""
        if isinstance(dest_weather, dict) and dest_weather.get("weather"):
            temp_c = dest_weather.get("temperature_c")
            t_str = f" {temp_c:g}°C" if isinstance(temp_c, (int, float)) else ""
            weather_hint = f"{dest_city} {dest_weather['weather']}{t_str}"
            if dest_weather.get("is_adverse"):
                weather_hint += " · 建议带伞"
        prep_text = " · ".join(filter(None, (weather_hint, " / ".join(prep_labels[:2]) or "核对身份证与检票口")))
        badge = {"booked": "已出票", "delayed": "延误预警", "cancelled": "已取消", "completed": "已完成"}.get(status, "已确认")
        details = {
            "kind": "departure",
            "origin": origin_st,
            "destination": dest_st,
            "service": service_no,
            "carrier": carrier,
            "mode": leg.get("mode") or "rail",
            "seat": leg.get("seat"),
            "gate": leg.get("gate_or_platform"),
            "crossesMidnight": bool(leg.get("crosses_midnight")),
            "preparations": prep_labels[:4],
            "workTitle": work["title"],
        }
        card = {
            "id": f"work_{wid}_leg_{lid}",
            "sourceWorkId": wid,
            "tripGroupId": group_id,
            "direction": direction,
            "category": "TRAVEL",
            "themeKey": "travel",
            "lifecycleStage": "ARCHIVED" if status == "completed" else "CONFIRMED",
            "time": time_str,
            "_sortMin": sort_min,
            "scheduledAt": at_iso,
            "endsAt": arr_iso,
            "city": dest_city or origin_city,
            "title": title,
            "subtitle": subtitle,
            "badge": badge,
            "entities": [x for x in (f"差旅 v{version}", service_no or carrier, leg.get("seat")) if x][:3],
            "scheduleDetails": details,
            "detailBlocks": ["SCHEDULE_OVERVIEW"],
            "notes": [{"text": c.get("label", ""), "done": bool(c.get("checked"))} for c in raw_checklist[:5] if c.get("label")],
            "reminderStrip": {"text": prep_text, "dismissed": False},
            "hasAlert": bool(disruption or status in ("delayed", "cancelled")),
            "travelDisruption": disruption,
            "deepLinks": links_for(lid),
        }
        if status == "completed":
            card["summary"] = f"差旅行程「{work['title']}」· 已完成"
            archived.append(card)
        else:
            active.append(card)
            if direction == "outbound" and outbound_card is None:
                outbound_card = card
            elif direction == "return" and return_card is None:
                return_card = card

    # 2. Stays (hotels / lodging)
    for stay in (trip.get("stays") or []):
        if not isinstance(stay, dict):
            continue
        sid = str(stay.get("id") or uuid4().hex[:8])
        at_iso = stay.get("check_in")
        end_iso = stay.get("check_out")
        time_str, sort_min = extract_time_minutes(stay.get("name") or "", at_iso, default_minutes=15 * 60)
        status = stay.get("status") or "planned"
        budget = stay.get("nightly_budget_yuan")
        subtitle = " · ".join(filter(None, (stay.get("address") or stay.get("near") or stay.get("city"),
                                            f"预算 ¥{budget}/晚" if budget else None)))
        card = {
            "id": f"work_{wid}_stay_{sid}",
            "sourceWorkId": wid,
            "tripGroupId": group_id,
            "category": "TRAVEL",
            "themeKey": "travel",
            "lifecycleStage": "ARCHIVED" if status == "completed" else "CONFIRMED",
            "time": time_str,
            "_sortMin": sort_min,
            "scheduledAt": at_iso,
            "endsAt": end_iso,
            "city": stay.get("city"),
            "title": stay.get("name") or "行程住宿",
            "subtitle": subtitle or work["title"],
            "badge": "已预订" if status == "booked" else "已确认",
            "entities": [x for x in ("差旅住宿", stay.get("city"), "支持晚到入住" if stay.get("late_check_in") else None) if x],
            "scheduleDetails": {
                "kind": "lodging",
                "place": stay.get("name"),
                "address": stay.get("address"),
                "city": stay.get("city"),
                "near": stay.get("near"),
                "workTitle": work["title"],
            },
            "detailBlocks": ["SCHEDULE_OVERVIEW"],
            "hasAlert": bool(disruptions.get(sid)),
            "travelDisruption": disruptions.get(sid),
            "deepLinks": links_for(sid),
        }
        if status == "completed":
            card["summary"] = f"住宿「{card['title']}」已退房归档"
            archived.append(card)
        else:
            active.append(card)

    # 3. Activities (dining / scenic / explore / meeting / shopping)
    act_cat_map = {
        "dining": ("DINING", "dining"),
        "shopping": ("SHOPPING", "shopping"),
        "meeting": ("OFFICE", "office"),
        "scenic": ("EXPLORE", "explore"),
        "explore": ("EXPLORE", "explore"),
    }
    for act in (trip.get("activities") or []):
        if not isinstance(act, dict):
            continue
        aid = str(act.get("id") or uuid4().hex[:8])
        cat, theme_key = act_cat_map.get(act.get("kind") or "", ("EXPLORE", "explore"))
        at_iso = act.get("start_at")
        end_iso = act.get("end_at")
        time_str, sort_min = extract_time_minutes(act.get("title") or "", at_iso, default_minutes=14 * 60)
        status = act.get("status") or "confirmed"
        disruption = disruptions.get(aid)
        city = act.get("city")
        city_weather = weather_brief.get(city) if city else None
        is_outdoor = bool(act.get("is_outdoor")) or cat == "EXPLORE"
        weather_adverse = bool(isinstance(city_weather, dict) and city_weather.get("is_adverse") and is_outdoor)
        if weather_adverse and not disruption:
            disruption = {
                "kind": "weather",
                "severity": "high",
                "summary": city_weather.get("adverse_reason") or f"{city} {city_weather.get('weather', '降雨')} · 建议切换室内 B 计划",
                "plan_b_action": "replace_indoor",
            }
        card = {
            "id": f"work_{wid}_act_{aid}",
            "sourceWorkId": wid,
            "tripGroupId": group_id,
            "category": cat,
            "themeKey": theme_key,
            "isOutdoor": is_outdoor,
            "city": city,
            "lifecycleStage": "ARCHIVED" if status == "completed" else "CONFIRMED",
            "time": time_str,
            "_sortMin": sort_min,
            "scheduledAt": at_iso,
            "endsAt": end_iso,
            "title": act.get("title") or work["title"],
            "subtitle": " · ".join(filter(None, (act.get("place"), city))) or work["title"],
            "badge": "已替代" if status == "replaced" else "天气预警" if (disruption or status == "disrupted") else "已确认",
            "entities": [x for x in (city, act.get("place"), "户外行程" if is_outdoor else None) if x][:3],
            "scheduleDetails": {
                "kind": "visit" if cat == "EXPLORE" else "dining" if cat == "DINING" else "meeting",
                "place": act.get("place"),
                "city": city,
                "notes": act.get("notes") or [],
                "workTitle": work["title"],
            },
            "detailBlocks": ["SCHEDULE_OVERVIEW"],
            "notes": [{"text": str(n), "done": False} for n in (act.get("notes") or [])[:4]],
            "hasAlert": bool(disruption or status == "disrupted"),
            "travelDisruption": disruption,
            "deepLinks": links_for(aid),
        }
        if status == "completed":
            card["summary"] = f"行程「{card['title']}」已完成"
            archived.append(card)
        else:
            active.append(card)

    relay = None
    if outbound_card and return_card:
        today = datetime.now(ZONE).date()
        if event_day(return_card, today) != event_day(outbound_card, today):
            relay = {
                **return_card,
                "parentEventId": outbound_card["id"],
            }
    return active, archived, relay


def _collect_agent_cards(agent_hub, user_id: str):
    """Read confirmed & proposal cards from user's isolated Cloud Agent store + consumed sources."""
    active_cards: list[dict[str, Any]] = []
    archived_cards: list[dict[str, Any]] = []
    consumed_sources: set[tuple[str, int]] = set()
    consumed_event_ids: set[str] = set()
    travel_relay: dict[str, Any] | None = None
    running_task_count = 0

    if agent_hub is None or user_id not in getattr(agent_hub, "entries", {}):
        return active_cards, archived_cards, consumed_sources, consumed_event_ids, travel_relay, running_task_count
    store = agent_hub.entries[user_id].app.state.store
    try:
        works = store.list_works()
    except Exception:
        return active_cards, archived_cards, consumed_sources, consumed_event_ids, travel_relay, running_task_count

    try:
        row = store.db.execute(
            "SELECT COUNT(*) AS cnt FROM tasks WHERE owner=? AND status IN ('queued','running')",
            (store.owner,),
        ).fetchone()
        running_task_count = int(row["cnt"]) if row else 0
    except Exception:
        running_task_count = 0

    for work in works:
        wid = work["id"]
        subagent_id = work.get("subagent_id", "information")
        state = work.get("state") or {}
        version = int(work.get("memory_version") or 0)
        produced_confirmed = False

        # 1. TravelAgent confirmed trip state (`state["trip"]`)
        trip = state.get("trip")
        if isinstance(trip, dict) and (trip.get("legs") or trip.get("stays") or trip.get("activities")):
            t_active, t_archived, t_relay = _map_travel_work(work, trip, version)
            active_cards.extend(t_active)
            archived_cards.extend(t_archived)
            if travel_relay is None and t_relay is not None:
                travel_relay = t_relay
            produced_confirmed = True

        # 2. Schedule items from confirmed state
        items = state.get("items")
        if isinstance(items, dict) and items:
            produced_confirmed = True
            for key, item in items.items():
                title = item.get("title") or work["title"]
                at_iso = item.get("at")
                time_str, sort_min = extract_time_minutes(title, at_iso, default_minutes=15 * 60)
                details = {
                    **item.get("details", {}),
                    "workTitle": work["title"],
                    "following": [items[following]["title"] for following in item.get("before", []) if following in items],
                }
                if item.get("status") == "completed":
                    archived_cards.append({
                        "id": f"work_{wid}_item_{key}",
                        "sourceWorkId": wid,
                        "time": time_str,
                        "scheduledAt": at_iso,
                        "endsAt": item.get("ends_at"),
                        "scheduleDetails": details,
                        "endTime": "",
                        "title": title,
                        "lifecycleStage": "ARCHIVED",
                        "summary": f"来自云端事项「{work['title']}」· 已标记完成并归档。",
                    })
                else:
                    cat, theme_key = classify_category(title, subagent_id)
                    if details.get("kind") in {"departure", "arrival"}:
                        cat, theme_key = "TRAVEL", "travel"
                    elif details.get("kind") == "visit":
                        cat, theme_key = "EXPLORE", "explore"
                    elif details.get("kind") == "dining":
                        cat, theme_key = "DINING", "dining"
                    elif details.get("kind") == "lodging":
                        cat, theme_key = "TRAVEL", "travel"
                    route = " → ".join(filter(None, (details.get("origin"), details.get("destination"))))
                    query = details.get("recommendation") or {}
                    subtitle = " · ".join(filter(None, (route or details.get("place") or query.get("near"), details.get("service"))))
                    inferred_city = query.get("city") or next((name for name in CITIES.values() if name in f"{title} {subtitle}"), None)
                    active_cards.append({
                        "id": f"work_{wid}_item_{key}",
                        "sourceWorkId": wid,
                        "scheduledAt": at_iso,
                        "endsAt": item.get("ends_at"),
                        "scheduleDetails": details,
                        "category": cat,
                        "themeKey": theme_key,
                        "isOutdoor": bool(cat == "EXPLORE" or _OUTDOOR_RE.search(f"{title} {subtitle}")),
                        "city": inferred_city,
                        "lifecycleStage": "CONFIRMED",
                        "time": time_str,
                        "_sortMin": sort_min,
                        "title": title,
                        "subtitle": subtitle or work["title"],
                        "badge": "已确认",
                        "entities": ["云端日程", f"v{version}", time_str],
                        "detailBlocks": ["SCHEDULE_OVERVIEW"],
                        "notes": [
                            {"text": f"云端事项：{work['title']}", "done": True},
                            {"text": f"安排时间：{at_iso or time_str}", "done": False},
                        ],
                        "reminderStrip": {
                            "text": " · ".join(details.get("preparations") or [f"已同步云端事项 v{version} · 可前往云端事项导出日历"]),
                            "dismissed": False,
                        },
                        "hasAlert": False,
                    })

        # 3. Party plan from confirmed state
        plan = state.get("plan")
        if isinstance(plan, dict):
            from screenmind.agents.party import party_start

            produced_confirmed = True
            participants = plan.get("participants") or []
            attending = [p for p in participants if p.get("status") == "attending"]
            declined = [p for p in participants if p.get("status") == "declined"]
            start = timestamp(state.get("scheduled_at")) or party_start(plan.get("time"))
            at_iso = start.isoformat() if start else None
            time_str, sort_min = extract_time_minutes("", at_iso) if at_iso else ("日期待确认", 24 * 60)
            party_title = re.sub(r"\s*[（(](?:标题|名称)?待确认[）)]\s*$", "", plan.get("title") or "").strip()
            if not party_title or party_title in ("待确认", "标题待确认", "名称待确认"):
                party_title = work["title"]
            location = plan.get("location") or "待确认地点"
            inferred_city = next((name for name in CITIES.values() if name in f"{party_title} {location}"), None)
            active_cards.append({
                "id": f"work_{wid}_party",
                "sourceWorkId": wid,
                "category": "DINING",
                "themeKey": "dining",
                "city": inferred_city,
                "lifecycleStage": "CONFIRMED",
                "time": time_str,
                "_sortMin": sort_min,
                "title": f"{party_title}（{len(attending)}人）",
                "subtitle": location,
                "badge": "已确认",
                "entities": [f"确定 {len(attending)} 人", plan.get("location", "待确认")],
                "selectedPlanIdx": 0,
                "scheduledAt": at_iso,
                "detailBlocks": ["SOURCE_DETAIL"],
                "reminderStrip": {
                    "text": f"{len(declined)} 人退出 · 请核对包厢与人均费用" if declined else f"已同步 {len(attending)} 位参与者",
                    "dismissed": False,
                },
                "hasAlert": bool(declined),
                "partyDeclinedCount": len(declined),
            })

        # Collect consumed (event_id, revision) across ALL committed versions of this confirmed work
        if version >= 1 and produced_confirmed:
            c_sources, c_eids = _committed_work_sources(store, wid, state)
            consumed_sources.update(c_sources)
            consumed_event_ids.update(c_eids)

        # 4. Pending waiting_input task proposal -> PROPOSAL card
        try:
            pending_rows = store.db.execute(
                "SELECT id FROM tasks WHERE owner=? AND work_id=? AND status='waiting_input' ORDER BY updated_at DESC LIMIT 1",
                (store.owner, wid),
            ).fetchall()
        except Exception:
            pending_rows = []
        for row in pending_rows:
            task = store.task(row["id"])
            if (task.get("interaction") or {}).get("kind") == "clarification":
                continue
            card_data = task.get("card") or {}
            proposal = task.get("memory_proposal") or {}
            trip_prop = proposal.get("trip") if isinstance(proposal, dict) else None
            if isinstance(trip_prop, dict):
                legs_cnt = len(trip_prop.get("legs") or [])
                dests = " / ".join(trip_prop.get("destinations") or [])
                summary = card_data.get("summary") or f"跨城行程提案 · {dests or work['title']}（{legs_cnt}段交通）"
                cat, theme_key = "TRAVEL", "travel"
            else:
                summary = card_data.get("summary") or "云端候选方案等待确认"
                cat, theme_key = classify_category(work["title"] + " " + summary, subagent_id)
            active_cards.append({
                "id": f"task_{task['id']}",
                "sourceWorkId": wid,
                "sourceTaskId": task["id"],
                "category": cat,
                "themeKey": theme_key,
                "lifecycleStage": "PROPOSAL",
                "time": "待确认",
                "_sortMin": 16 * 60,
                "title": card_data.get("title") or work["title"],
                "subtitle": summary,
                "badge": "待拍板",
                "entities": ["云端候选", subagent_id, "需确认"],
                "selectedPlanIdx": 0,
                "detailBlocks": ["SOURCE_DETAIL"],
                "notes": [{"text": f"{f.get('label')}: {f.get('value')}", "done": False} for f in card_data.get("fields", [])[:4]],
                "hasAlert": False,
            })

    return active_cards, archived_cards, consumed_sources, consumed_event_ids, travel_relay, running_task_count


# =============================================================================
# LIVE ALERT_PULSE (WEATHER + CHAT DISRUPTION) & DYNAMIC GAP_SUGGESTION ENGINE
# =============================================================================

def _is_outdoor_card(card: dict[str, Any]) -> bool:
    if card.get("isOutdoor"):
        return True
    if card.get("category") == "EXPLORE":
        return True
    blob = " ".join(filter(None, (card.get("title"), card.get("subtitle"), card.get("originalText"))))
    return bool(_OUTDOOR_RE.search(blob))


def _build_live_plan_b_options(
    card: dict[str, Any],
    nxt: dict[str, Any] | None,
    *,
    home_context=None,
    city_code: str | None = None,
    anchor_coord: str | None = None,
    weather_reason: str = "",
) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (alertType, alertLabel, planBOptions) for a live alerted card."""
    disruption = card.get("travelDisruption") if isinstance(card.get("travelDisruption"), dict) else None
    options: list[dict[str, Any]] = []
    cid = card["id"]

    # 1. Disruption explicitly provided by TravelAgent
    if disruption:
        kind = str(disruption.get("kind") or "weather").upper()
        summary = disruption.get("summary") or f"{card['title'][:12]} 监测到异常变动 · 点击查看 B 计划"
        if disruption.get("plan_b_venue"):
            venue = disruption["plan_b_venue"]
            addr = disruption.get("plan_b_address") or ""
            options.append({
                "id": "travel_plan_b",
                "actionId": "APPLY_PLAN_B",
                "title": disruption.get("plan_b_title") or f"切换室内备选：{venue}",
                "subtitle": addr or "云端 TravelAgent + 高德 MCP 推荐室内方案",
                "kind": disruption.get("plan_b_action") or "replace_indoor",
                "payload": {
                    "eventId": cid,
                    "choice": disruption.get("plan_b_action") or "replace_indoor",
                    "venueName": venue,
                    "venueAddress": addr,
                },
            })
        if kind == "WEATHER" and not options:
            indoor = (
                home_context.indoor_alternatives(city_code, near_coord=anchor_coord, near_name=card.get("city"))
                if home_context is not None
                else [{**item, "source": "fallback"} for item in CITY_INDOOR_FALLBACKS.get(city_code or "", [])[:2]]
            )
            for idx, alt in enumerate(indoor[:2]):
                walk = f"步行约 {alt['walkMinutes']} 分钟" if alt.get("walkMinutes") else "附近室内直达"
                options.append({
                    "id": f"indoor_alt_{idx}",
                    "actionId": "APPLY_PLAN_B",
                    "title": f"室内备选：{alt['name']}",
                    "subtitle": f"{walk} · {alt.get('address') or alt.get('category', '避雨空间')}",
                    "kind": "replace_indoor",
                    "payload": {
                        "eventId": cid,
                        "choice": "replace_indoor",
                        "venueName": alt["name"],
                        "venueAddress": alt.get("address") or "",
                        "placeId": alt.get("placeId"),
                    },
                })
        options.append({
            "id": "shift_60m",
            "actionId": "APPLY_PLAN_B",
            "title": "顺延 60 分钟避开高峰/异常",
            "subtitle": "自动重算后续日程衔接",
            "kind": "shift_time",
            "payload": {"eventId": cid, "choice": "shift_time", "shiftMinutes": 60},
        })
        return kind, summary, options

    # 2. Live AMap Weather alert on an outdoor event
    if weather_reason:
        city_label = CITIES.get(city_code or "", card.get("city") or "")
        label = f"{city_label + ' ' if city_label else ''}{weather_reason} · 户外行程预警 · 点击切换室内 B 计划"
        indoor = (
            home_context.indoor_alternatives(city_code, near_coord=anchor_coord, near_name=city_label)
            if home_context is not None
            else [{**item, "source": "fallback"} for item in CITY_INDOOR_FALLBACKS.get(city_code or "", [])[:2]]
        )
        for idx, alt in enumerate(indoor[:2]):
            walk = f"步行约 {alt['walkMinutes']} 分钟" if alt.get("walkMinutes") else "室内避雨"
            options.append({
                "id": f"indoor_alt_{idx}",
                "actionId": "APPLY_PLAN_B",
                "title": f"切换室内：{alt['name']}",
                "subtitle": f"{walk} · {alt.get('address') or alt.get('category', '室内备选')}",
                "kind": "replace_indoor",
                "payload": {
                    "eventId": cid,
                    "choice": "replace_indoor",
                    "venueName": alt["name"],
                    "venueAddress": alt.get("address") or "",
                    "placeId": alt.get("placeId"),
                },
            })
        options.append({
            "id": "shift_weather_60m",
            "actionId": "APPLY_PLAN_B",
            "title": "顺延 60 分钟待天气好转",
            "subtitle": "保留原行程并自动调整后续时间",
            "kind": "shift_time",
            "payload": {"eventId": cid, "choice": "shift_time", "shiftMinutes": 60},
        })
        return "WEATHER", label, options

    # 3. Party dropout alert
    if card.get("partyDeclinedCount"):
        cnt = card["partyDeclinedCount"]
        label = f"{cnt} 人退出聚餐 · 点击确认重算人均费用与包厢"
        options.append({
            "id": "shift_party_30m",
            "actionId": "APPLY_PLAN_B",
            "title": "顺延 30 分钟等待确认人员",
            "subtitle": "通知同行人并更新到店时间",
            "kind": "shift_time",
            "payload": {"eventId": cid, "choice": "shift_time", "shiftMinutes": 30},
        })
        return "DROPOUT", label, options

    # 4. Chat disruption keywords (延误/取消/闭店/暴雨/临时改期)
    text = card.get("originalText") or card.get("title") or ""
    if "闭店" in text or "歇业" in text:
        alert_type = "CLOSURE"
        label = f"{card['title'][:12]} 监测到闭店变动 · 点击切换备选去处"
        indoor = (
            home_context.indoor_alternatives(city_code, near_coord=anchor_coord, near_name=card.get("city"))
            if home_context is not None
            else []
        )
        if indoor:
            alt = indoor[0]
            options.append({
                "id": "closure_alt_0",
                "actionId": "APPLY_PLAN_B",
                "title": f"切换附近备选：{alt['name']}",
                "subtitle": alt.get("address") or "高德附近高分备选",
                "kind": "replace_indoor",
                "payload": {
                    "eventId": cid,
                    "choice": "replace_indoor",
                    "venueName": alt["name"],
                    "venueAddress": alt.get("address") or "",
                    "placeId": alt.get("placeId"),
                },
            })
    else:
        alert_type = "DELAY"
        label = f"{card['title'][:12]} 监测到异常变动 · 点击查看 B 计划"
        if card.get("category") == "TRAVEL":
            options.append({
                "id": "switch_hsr",
                "actionId": "APPLY_PLAN_B",
                "title": "改签高铁备选方案（准点率 99%）",
                "subtitle": "自动切换高铁并通知后续衔接",
                "kind": "switch_transport",
                "payload": {"eventId": cid, "choice": "switch_hsr"},
            })
    shift_target = nxt["title"][:10] if nxt else card["title"][:10]
    options.append({
        "id": "shift_45m",
        "actionId": "APPLY_PLAN_B",
        "title": f"一键顺延 45 分钟（{shift_target}）",
        "subtitle": "平滑消解延误与改期冲突",
        "kind": "shift_time",
        "payload": {"eventId": cid, "choice": "shift_time", "shiftMinutes": 45},
    })
    return alert_type, label, options


def _compute_connectors(
    events: list[dict[str, Any]],
    day,
    alert_card_id: str | None,
    *,
    home_context=None,
    user_state: dict[str, Any] | None = None,
    live: bool = False,
    lat: float | None = None,
    lng: float | None = None,
) -> None:
    """Apply the 4 dynamic connector semantics (with live weather alerts + dynamic gap POIs)."""
    user_state = user_state or {}
    default_city_code = user_state.get("homeCityCode")
    places = user_state.get("homePlaces") or {}
    today = datetime.now(ZONE).date()
    default_weather = home_context.weather(default_city_code) if (home_context and default_city_code and day == today) else None
    default_adverse, default_weather_reason = is_adverse_weather(default_weather)

    for idx, ev in enumerate(events):
        nxt = events[idx + 1] if idx + 1 < len(events) else None
        card_city_code = city_code_for_name(ev.get("city")) or default_city_code
        card_weather = (
            home_context.weather(card_city_code)
            if (home_context and card_city_code and day == today)
            else default_weather
        )
        is_rainy, weather_reason = is_adverse_weather(card_weather)
        if not is_rainy and default_adverse and (not card_city_code or card_city_code == default_city_code):
            is_rainy, weather_reason = default_adverse, default_weather_reason

        place_info = places.get(ev["id"])
        anchor_coord = home_context.cached_place_coord(place_info.get("placeId")) if (home_context and place_info) else None
        if anchor_coord is None and lat is not None and lng is not None:
            anchor_coord = f"{lng:.6f},{lat:.6f}"

        alert_resolved = bool((user_state.get("cardOverrides") or {}).get(ev["id"], {}).get("alertResolved"))
        outdoor_weather_alert = bool(is_rainy and _is_outdoor_card(ev) and not alert_resolved and ev.get("lifecycleStage") != "ARCHIVED")
        has_alert = (
            (bool(ev.get("hasAlert")) and not alert_resolved)
            or outdoor_weather_alert
            or bool(alert_card_id and ev["id"] == alert_card_id)
        )

        # Enrich pre-departure reminderStrip with live weather when available
        if ev.get("category") == "TRAVEL" and isinstance(ev.get("reminderStrip"), dict) and card_weather and card_weather.get("status") == "available":
            c_name = CITIES.get(card_city_code or "", ev.get("city") or "")
            cond = card_weather.get("condition", "")
            temp_c = card_weather.get("temperatureC")
            t_str = f" {temp_c:g}°C" if isinstance(temp_c, (int, float)) else ""
            rain_tip = " · 建议带伞" if is_rainy else ""
            prefix = f"{c_name} {cond}{t_str}{rain_tip}".strip()
            existing_text = ev["reminderStrip"].get("text") or ""
            if prefix and cond not in existing_text:
                ev["reminderStrip"]["text"] = f"{prefix} · {existing_text}" if existing_text else prefix

        if has_alert:
            alert_type, alert_label, plan_b_options = _build_live_plan_b_options(
                ev,
                nxt,
                home_context=home_context,
                city_code=card_city_code,
                anchor_coord=anchor_coord,
                weather_reason=weather_reason if outdoor_weather_alert else "",
            )
            ev["activeAlert"] = {
                "alertType": alert_type,
                "severity": "HIGH",
                "label": alert_label,
                "planBOptions": plan_b_options,
            }
            if nxt is not None and not ev.get("_connectorLocked"):
                ev["connectorToNext"] = {
                    "connectorState": "ALERT_PULSE",
                    "targetEventId": nxt["id"],
                    "alertType": alert_type,
                    "severity": "HIGH",
                    "label": alert_label,
                    "planBOptions": plan_b_options,
                }
            elif nxt is None:
                ev["connectorToNext"] = None
            continue

        if nxt is None:
            ev["connectorToNext"] = None
            continue
        if ev.get("_connectorLocked"):
            continue

        cur_start, cur_end = event_bounds(ev, day)
        nxt_start, _ = event_bounds(nxt, day)
        if cur_start and nxt_start and not (ev.get("allDay") or nxt.get("allDay")):
            gap = int((nxt_start - (cur_end or cur_start)).total_seconds() // 60)
            if gap < 50:
                ev["connectorToNext"] = {
                    "connectorState": "CONFLICT_DASHED",
                    "label": f"重叠 {abs(gap)} 分钟" if gap < 0 else f"间隔 {gap} 分钟 · 衔接紧张",
                    "actionLabel": "一键顺延 30m",
                }
            elif gap > 180:
                hours = round(gap / 60.0, 1)
                anchor_time = (cur_end or (cur_start + timedelta(minutes=60))) + timedelta(minutes=25)
                suggest_time = anchor_time.astimezone(ZONE).strftime("%H:%M")
                if home_context is not None:
                    spots = home_context.gap_spots_for(
                        card_city_code,
                        lat=lat,
                        lng=lng,
                        anchor_coord=anchor_coord,
                        start_time=suggest_time,
                        gap_minutes=gap,
                        is_rainy=is_rainy,
                    )
                else:
                    pool = CITY_GAP_FALLBACKS.get(card_city_code or "", {}).get("rainy" if is_rainy else "sunny")
                    if pool:
                        spots = [
                            {
                                "time": suggest_time,
                                "title": s["title"],
                                "subtitle": f"步行 {s['walkMinutes']}m · {s['note']} · 停留 {s['durationMinutes']} 分钟",
                                "detail": f"{suggest_time} · 距离 {s['distanceMeters']}m · {s['address']}",
                                "durationMinutes": s["durationMinutes"],
                                "walkMinutes": s["walkMinutes"],
                                "distanceMeters": s["distanceMeters"],
                                "placeId": s["placeId"],
                                "address": s["address"],
                                "category": s["category"],
                                "source": "fallback",
                            }
                            for s in pool[:2]
                        ]
                    else:
                        spots = copy.deepcopy(DEFAULT_GAP_SPOTS)
                        for s in spots:
                            s["time"] = suggest_time
                ev["connectorToNext"] = {
                    "connectorState": "GAP_SUGGESTION",
                    "gapHours": f"{hours}h",
                    "gapMinutes": gap,
                    "label": f"空档 {hours}h · 附近补白 ✦",
                    "gapSpots": spots,
                }
            else:
                ev["connectorToNext"] = {
                    "connectorState": "NORMAL_SOLID",
                    "label": "行程充裕",
                }
        else:
            ev["connectorToNext"] = {
                "connectorState": "NORMAL_SOLID",
                "label": "行程充裕",
            }
        ev["connectorToNext"]["targetEventId"] = nxt["id"]


def _apply_overrides(card: dict[str, Any], overrides: dict[str, Any]) -> None:
    ov = overrides.get(card["id"])
    if not isinstance(ov, dict):
        return
    for key in ("lifecycleStage", "completedAt", "selectedPlanIdx", "time", "scheduledAt", "endsAt",
                "endTime", "scheduleDate", "title", "subtitle", "badge", "isOutdoor"):
        if key in ov:
            card[key] = ov[key]
    if card.get("ticketSourceEventId") and card.get("lifecycleStage") != "ARCHIVED":
        card.update(lifecycleStage="CONFIRMED", badge="已出票")
    if "reminderDismissed" in ov and isinstance(card.get("reminderStrip"), dict):
        card["reminderStrip"]["dismissed"] = bool(ov["reminderDismissed"])
    if "connectorToNext" in ov:
        card["connectorToNext"] = ov["connectorToNext"]
        card["_connectorLocked"] = True
    if "checklistDone" in ov and isinstance(card.get("checklist"), list):
        done_map = ov["checklistDone"]
        for i, item in enumerate(card["checklist"]):
            if str(i) in done_map:
                item["done"] = bool(done_map[str(i)])
        done_cnt = sum(1 for c in card["checklist"] if c.get("done"))
        card["badge"] = f"{done_cnt}/{len(card['checklist'])}"
    if "notesDone" in ov and isinstance(card.get("notes"), list):
        done_map = ov["notesDone"]
        for i, item in enumerate(card["notes"]):
            if str(i) in done_map:
                item["done"] = bool(done_map[str(i)])
    if ov.get("alertResolved"):
        card["hasAlert"] = False
        card.pop("activeAlert", None)


def build_home_sdui(
    conn,
    agent_hub,
    user_id: str,
    *,
    live: bool = False,
    home_context=None,
    lat: float | None = None,
    lng: float | None = None,
) -> dict[str, Any]:
    """Generate the complete AuraFlow SDUI v2.4.0 home payload for the authenticated user."""
    user_state = load_user_state(conn, user_id)
    if live and user_state["showcaseMode"]:
        user_state = user_state.get("liveState") or default_user_state()
    dismissed = set(user_state.get("dismissedIds") or [])
    overrides = user_state.get("cardOverrides") or {}
    weather_mode = user_state.get("weatherMode", "sunny")
    if weather_mode not in ("sunny", "rainy"):
        weather_mode = "sunny"
    weather_ctx = (
        {"mode": "sunny", "label": "晴朗微风 21°C", "city": "上海"}
        if weather_mode == "sunny"
        else {"mode": "rainy", "label": "细雨微凉 15°C", "city": "上海"}
    )

    # Read real user events & noise weights
    event_rows = conn.execute(
        "SELECT body FROM events WHERE user_id=? ORDER BY rowid DESC", (user_id,)
    ).fetchall()
    raw_events = [json.loads(r["body"]) for r in event_rows]
    noise_weights = load_noise_weights(conn, user_id)

    # Collect Agent works, tasks, consumed sources, and TravelAgent relay
    (
        agent_active,
        agent_archived,
        consumed_sources,
        consumed_event_ids,
        travel_relay,
        running_task_count,
    ) = _collect_agent_cards(agent_hub, user_id)

    showcase_mode = bool(user_state.get("showcaseMode"))
    archived_events: list[dict[str, Any]] = []
    timeline_events: list[dict[str, Any]] = []
    cross_day_relay: dict[str, Any] | None = None
    suppressed_by_learning = 0

    if showcase_mode:
        tpl = showcase_template()
        archived_events = tpl["archivedEvents"]
        timeline_events = tpl["events"]
        cross_day_relay = tpl["crossDayRelay"]
        for ev in timeline_events:
            ev["_connectorLocked"] = True
        if user_state.get("simulatedSmsTicket"):
            for ev in timeline_events:
                if ev["id"] == "evt_travel_outbound":
                    p = ev["plans"][0]
                    ev.update(lifecycleStage="CONFIRMED", time=p["dep"], endTime=p["arr"])
                    ev["title"] = f"北京 → 上海 · {p['carrier'].split(' ')[1]}"
                    ev["subtitle"] = f"{p['depHub']} · {p['seat']}"
                    ev["badge"] = "已出票"
        if user_state.get("simulatedAlertCardId"):
            for ev in timeline_events:
                if ev["id"] == user_state["simulatedAlertCardId"]:
                    ev["connectorToNext"] = {
                        "connectorState": "ALERT_PULSE",
                        "label": "MU5102 预计延误 75m · 点击查看 B 计划",
                    }
    else:
        archived_events.extend(agent_archived)
        timeline_events.extend(agent_active)
        if travel_relay is not None and travel_relay["id"] not in dismissed:
            cross_day_relay = travel_relay
        clue_cards = []
        for event in raw_events:
            card = _build_card_from_event(event)
            if card is None:
                continue
            source = (event["event_id"], int(event["revision"]))
            # v0.4.24 Bug Fix: suppress raw clue if this exact (event_id, revision) was confirmed into ANY Cloud Agent work
            if source in consumed_sources or event["event_id"] in consumed_event_ids:
                continue
            # Adaptive Negative-Feedback Learning: suppress repeat misjudgments cleanly
            if card["id"] not in dismissed:
                score, _ = score_noise_for_card(
                    noise_weights,
                    card,
                    chat_id=card.get("sourceChatId"),
                    sender=card.get("sender"),
                )
                if score >= NOISE_THRESHOLD:
                    suppressed_by_learning += 1
                    continue
            clue_cards.append(card)
        for card in _link_ticket_receipts(clue_cards):
            timeline_events.append(card)
            if cross_day_relay is None and card["id"] not in dismissed:
                cross_day_relay = _return_leg(card)

    # Merge user-adopted explore / gap-filled cards
    for adopted in user_state.get("adoptedEvents") or []:
        if adopted.get("id") not in dismissed:
            card = copy.deepcopy(adopted)
            if card["id"].startswith("evt_gap_"):
                minutes = card.get("durationMinutes") or gap_duration_minutes(card.get("subtitle"))
                card["durationMinutes"] = minutes
                if isinstance(card.get("exploreMeta"), dict):
                    card["exploreMeta"]["duration"] = duration_label(minutes)
                if minutes is not None and isinstance(card.get("subtitle"), str):
                    card["subtitle"] = gap_subtitle(card["subtitle"], minutes)
            timeline_events.append(card)

    # Optional simulated joke misjudgment card
    if user_state.get("simulatedJoke") and "evt_joke_paris" not in dismissed:
        timeline_events.insert(0, {
            "id": "evt_joke_paris",
            "category": "TRAVEL",
            "themeKey": "explore",
            "lifecycleStage": "PROPOSAL",
            "isMisjudgment": True,
            "confidence": 0.42,
            "time": "明日 09:00",
            "_sortMin": 9 * 60,
            "title": "北京 → 巴黎 · 喝咖啡（疑似玩笑）",
            "subtitle": "← 左滑雾化移除 · 纠正 AI 闲聊语境",
            "badge": "待拍板",
            "connectorToNext": {"connectorState": "NORMAL_SOLID", "label": "待确认跨国意图"},
            "entities": ["群聊捕获", "置信度 42%", "支持左滑雾化"],
            "originalText": "走，明天飞巴黎喝咖啡！",
            "detailBlocks": ["SUMMARY_CARD"],
            "_connectorLocked": True,
        })

    # Filter out dismissed cards & apply overrides
    timeline_events = [e for e in timeline_events if e["id"] not in dismissed]
    for ev in timeline_events:
        _apply_overrides(ev, overrides)
    if cross_day_relay and cross_day_relay["id"] in dismissed:
        cross_day_relay = None
    if cross_day_relay is not None:
        _apply_overrides(cross_day_relay, overrides)

    if showcase_mode:
        completed = [card for card in timeline_events if card["lifecycleStage"] == "ARCHIVED"]
        archived_events.extend({**card, "summary": "已标记完成"} for card in completed)
        timeline_events = [card for card in timeline_events if card["lifecycleStage"] != "ARCHIVED"]
        if user_state.get("adoptedEvents"):
            timeline_events.sort(key=lambda card: extract_time_minutes(card["time"], default_minutes=1440)[1])
    else:
        timeline_events.sort(key=lambda x: extract_time_minutes(x["time"], default_minutes=1440)[1])
        by_day: dict[Any, list[dict[str, Any]]] = {}
        today = datetime.now(ZONE).date()
        for card in timeline_events:
            if card["lifecycleStage"] != "ARCHIVED":
                by_day.setdefault(event_day(card, today), []).append(card)
        for day, cards in by_day.items():
            _compute_connectors(
                cards,
                day,
                user_state.get("simulatedAlertCardId"),
                home_context=home_context,
                user_state=user_state,
                live=live,
                lat=lat,
                lng=lng,
            )

    for ev in timeline_events:
        ev.pop("_sortMin", None)
        ev.pop("_connectorLocked", None)
        ev.pop("hasAlert", None)
        ev.pop("travelDisruption", None)
        ev.pop("partyDeclinedCount", None)

    # Macro Day Mode Dispatcher
    day_mode_override = user_state.get("dayModeOverride", "AUTO")
    if day_mode_override in ("ACTIVE_TIMELINE", "EMPTY_EXPLORE", "REST_MODE"):
        day_mode = day_mode_override
        if day_mode == "ACTIVE_TIMELINE" and not timeline_events:
            day_mode = "EMPTY_EXPLORE"
    else:
        day_mode = "ACTIVE_TIMELINE" if timeline_events else "EMPTY_EXPLORE"

    # Live weatherContext enrichment (only when live AMap weather is available; empty otherwise)
    live_weather_ctx = {"mode": "unknown", "label": "", "city": ""}
    if live and home_context is not None:
        code = user_state.get("homeCityCode")
        w = home_context.weather(code) if code else None
        if w and w.get("status") == "available":
            city_name = CITIES.get(code, "")
            live_weather_ctx = {
                "mode": weather_mode_from_snapshot(w),
                "label": f"{city_name} · {w['condition']} {w['temperatureC']:g}°C",
                "city": city_name,
            }

    explore_list = EXPLORE_PRESETS[weather_mode]
    explore_idx = int(user_state.get("exploreIndex", 0)) % len(explore_list)

    # Active theme derives from macro mode or top focus card
    if day_mode == "EMPTY_EXPLORE":
        active_theme = "explore"
    elif day_mode == "REST_MODE":
        active_theme = "rest"
    else:
        focus = next((e for e in timeline_events if e["id"] == "evt_travel_outbound"), timeline_events[0] if timeline_events else None)
        active_theme = focus["themeKey"] if focus else "travel"

    fb_row = conn.execute("SELECT COUNT(*) AS cnt FROM home_feedback WHERE user_id=?", (user_id,)).fetchone()
    feedback_count = int(fb_row["cnt"]) if fb_row else 0

    return {
        "protocolVersion": PROTOCOL_VERSION,
        "dismissedIds": sorted(dismissed),
        "dayMode": day_mode,
        "dayModeOverride": day_mode_override,
        "showcaseMode": showcase_mode,
        "activeTheme": active_theme,
        "weatherContext": live_weather_ctx if live else weather_ctx,
        "exploreIndex": explore_idx,
        "explorePresets": {} if live else EXPLORE_PRESETS,
        "diningFriends": [] if live else DINING_FRIENDS,
        "archivedEvents": archived_events,
        "events": timeline_events,
        "crossDayRelay": cross_day_relay,
        "stats": {
            "totalActive": len(timeline_events),
            "proposalCount": sum(1 for e in timeline_events if e.get("lifecycleStage") == "PROPOSAL"),
            "archivedCount": len(archived_events),
            "negativeFeedbackCount": feedback_count,
            "suppressedByLearningCount": suppressed_by_learning,
            "runningTaskCount": running_task_count,
            "realEventCount": len(raw_events),
        },
        "dailyFootprint": (
            f"今日已沉降 {len(archived_events)} 项日程 · 已记录 {len(raw_events)} 条线索"
            if archived_events
            else None
        ),
    }


# =============================================================================
# PYDANTIC ACTION INPUT & FASTAPI ROUTES
# =============================================================================

class HomeSduiAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "set_day_mode",
        "set_weather",
        "cycle_explore",
        "adopt_explore",
        "select_plan",
        "confirm_card",
        "complete_card",
        "dismiss_reminder",
        "resolve_conflict",
        "insert_gap_spot",
        "apply_plan_b",
        "toggle_checklist",
        "toggle_note",
        "dismiss_misjudgment",
        "undo_dismiss",
        "simulate_scenario",
    ]
    day_mode: Literal["AUTO", "ACTIVE_TIMELINE", "EMPTY_EXPLORE", "REST_MODE"] | None = None
    weather: Literal["sunny", "rainy"] | None = None
    card_id: str | None = Field(default=None, max_length=120)
    plan_idx: int | None = Field(default=None, ge=0, le=10)
    item_idx: int | None = Field(default=None, ge=0, le=50)
    shift_minutes: int | None = Field(default=30, ge=5, le=240)
    time: str | None = Field(default=None, max_length=32)
    duration_minutes: int | None = Field(default=None, strict=True, gt=0, le=1440)
    title: str | None = Field(default=None, max_length=120)
    subtitle: str | None = Field(default=None, max_length=200)
    choice: str | None = Field(default=None, max_length=64)
    venue_name: str | None = Field(default=None, max_length=120)
    venue_address: str | None = Field(default=None, max_length=200)
    place_id: str | None = Field(default=None, max_length=64)
    schedule_date: str | None = Field(default=None, max_length=16)
    reason: str | None = Field(default="", max_length=300)
    source_chat_id: str | None = Field(default=None, max_length=120)
    sender: str | None = Field(default=None, max_length=60)
    scenario: Literal[
        "load_showcase",
        "exit_showcase",
        "sms_ticket",
        "emergency_alert",
        "joke_misjudgment",
        "reset_flight_proposal",
        "reset_showcase",
    ] | None = None


def apply_home_action(
    conn,
    agent_hub,
    user_id: str,
    req: HomeSduiAction,
    *,
    live: bool = False,
    home_context=None,
) -> dict[str, Any]:
    state = load_user_state(conn, user_id)
    showcase = state if live and state["showcaseMode"] else None
    if showcase is not None:
        state = showcase.get("liveState") or default_user_state()
    overrides = state.setdefault("cardOverrides", {})
    act = req.action
    day = datetime.now(ZONE).date()
    date_key = req.schedule_date or day.isoformat()
    daily = state.get("days", {}).get(date_key, {})
    if act in ("set_day_mode", "adopt_explore"):
        daily.pop("mode", None)
    if act in ("set_weather", "cycle_explore"):
        state["exploreIndex"] = daily.pop("exploreIndex", state.get("exploreIndex", 0))
    if live and act not in (
        "confirm_card",
        "complete_card",
        "dismiss_reminder",
        "dismiss_misjudgment",
        "undo_dismiss",
        "apply_plan_b",
        "insert_gap_spot",
        "resolve_conflict",
    ):
        raise HTTPException(422, "此操作仅适用于示例场景")

    target = None
    if act in ("confirm_card", "dismiss_misjudgment", "dismiss_reminder", "complete_card"):
        if act == "dismiss_misjudgment" and req.card_id in state["dismissedIds"]:
            return build_home_sdui(conn, agent_hub, user_id, live=live, home_context=home_context)
        doc = build_home_sdui(conn, agent_hub, user_id, live=live, home_context=home_context)
        cards = doc["events"] + doc["archivedEvents"] + ([doc["crossDayRelay"]] if doc["crossDayRelay"] else [])
        target = next((card for card in cards if card["id"] == req.card_id), None)
        if target is None:
            raise HTTPException(404, "首页事项已变化，请刷新")
        if act in ("confirm_card", "complete_card") and target.get("sourceWorkId"):
            raise HTTPException(409, "请在关联的云端事项中处理")
        if act == "complete_card" and target["lifecycleStage"] == "ARCHIVED":
            return doc
        if act == "confirm_card" and target["lifecycleStage"] == "ARCHIVED":
            raise HTTPException(409, "已归档事项不能重新确认")
        if act == "dismiss_misjudgment" and target["lifecycleStage"] != "PROPOSAL":
            raise HTTPException(409, "仅可移除待确认提案")

    if act == "complete_card":
        completion = overrides.setdefault(req.card_id, {})
        completion.setdefault("completedAt", datetime.now(timezone.utc).isoformat())
        completion.update(lifecycleStage="ARCHIVED", badge="已完成")
    elif act == "set_day_mode":
        if not req.day_mode:
            raise HTTPException(422, "缺少 day_mode")
        state["dayModeOverride"] = req.day_mode

    elif act == "set_weather":
        if not req.weather:
            raise HTTPException(422, "缺少 weather")
        state["weatherMode"] = req.weather
        state["exploreIndex"] = 0

    elif act == "cycle_explore":
        w = state.get("weatherMode", "sunny")
        state["exploreIndex"] = (int(state.get("exploreIndex", 0)) + 1) % len(EXPLORE_PRESETS[w])

    elif act == "adopt_explore":
        w = state.get("weatherMode", "sunny")
        preset = EXPLORE_PRESETS[w][int(state.get("exploreIndex", 0)) % len(EXPLORE_PRESETS[w])]
        now_ms = int(time.time() * 1000)
        adopted = []
        for idx, stop in enumerate(preset["stops"]):
            adopted.append({
                "id": f"evt_explore_{now_ms}_{idx}",
                "category": "EXPLORE",
                "themeKey": "explore",
                "lifecycleStage": "CONFIRMED",
                "time": stop["time"],
                "_sortMin": extract_time_minutes(stop["time"])[1],
                "title": stop["name"],
                "subtitle": f"{stop['dist']} · {stop['note']}",
                "badge": "漫游已定",
                "connectorToNext": (
                    {"connectorState": "NORMAL_SOLID", "label": "漫步衔接"}
                    if idx < len(preset["stops"]) - 1
                    else None
                ),
                "_connectorLocked": True,
                "entities": [preset["tag"], stop["dist"], "晴朗微风 21°C" if w == "sunny" else "细雨微凉 15°C"],
                "detailBlocks": ["EXPLORE_ROUTE_CARD"],
                "exploreMeta": {
                    "tripTitle": preset["title"],
                    "duration": preset["duration"],
                    "note": stop["note"],
                    "stops": preset["stops"],
                    "currentStopIdx": idx,
                },
            })
        state["adoptedEvents"] = adopted
        state["dayModeOverride"] = "ACTIVE_TIMELINE"

    elif act == "select_plan":
        if not req.card_id or req.plan_idx is None:
            raise HTTPException(422, "缺少 card_id 或 plan_idx")
        ov = overrides.setdefault(req.card_id, {})
        ov["selectedPlanIdx"] = req.plan_idx

    elif act == "confirm_card":
        if not req.card_id:
            raise HTTPException(422, "缺少 card_id")
        ov = overrides.setdefault(req.card_id, {})
        ov["lifecycleStage"] = "CONFIRMED"
        if target:
            cat = target.get("category")
            plans = target.get("plans") or []
            p_idx = int(ov.get("selectedPlanIdx", target.get("selectedPlanIdx", 0)))
            if cat == "TRAVEL" and plans and 0 <= p_idx < len(plans):
                p = plans[p_idx]
                direction = target.get("direction", "outbound")
                ov.update(time=p["dep"], endTime=p["arr"], endsAt=None, scheduledAt=None,
                          scheduleDate=event_day(target, day).isoformat())
                ov["title"] = f"{'上海 → 北京' if direction == 'return' else '北京 → 上海'} · {p['carrier'].split(' ')[-1]}"
                ov["subtitle"] = f"{p['depHub']} · {p['seat']}"
                ov["badge"] = "已出票"
            elif cat == "DINING" and plans and 0 <= p_idx < len(plans):
                r = plans[p_idx]
                parts = [s.strip() for s in r["name"].split("·")]
                ov["title"] = f"{parts[1] if len(parts) > 1 else '外滩'} · {parts[0]}（4人）"
                ov["subtitle"] = f"{r['room']} · 已同步群聊"
                ov["badge"] = "已订座"
            elif cat == "SHOPPING" and state["showcaseMode"]:
                ov["subtitle"] = "已领 2 张满减券 · 3件现货清单"
            else:
                ov["badge"] = "已确认"

    elif act == "dismiss_reminder":
        if not req.card_id:
            raise HTTPException(422, "缺少 card_id")
        ov = overrides.setdefault(req.card_id, {})
        ov["reminderDismissed"] = True

    elif act == "resolve_conflict":
        if not req.card_id:
            raise HTTPException(422, "缺少 card_id")
        current_doc = build_home_sdui(conn, agent_hub, user_id, live=live, home_context=home_context)
        events = current_doc["events"]
        idx = next((i for i, e in enumerate(events) if e["id"] == req.card_id), None)
        ov = overrides.setdefault(req.card_id, {})
        ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": "已顺延 · 预留 25m 缓冲"}
        if idx is not None and idx + 1 < len(events):
            nxt = events[idx + 1]
            nxt_ov = overrides.setdefault(nxt["id"], {})
            shifted = shift_schedule(nxt, event_day(nxt, day), req.shift_minutes or 30)
            if not shifted:
                raise HTTPException(409, "事项没有可顺延的开始时间")
            nxt_ov.update(shifted)

    elif act == "insert_gap_spot":
        if not req.card_id or not req.title:
            raise HTTPException(422, "缺少 card_id 或 title")
        ov = overrides.setdefault(req.card_id, {})
        ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": "顺路衔接"}
        t_str = req.time or "12:00"
        if clock(t_str) is None:
            raise HTTPException(422, "空档安排需提供有效的开始时间")
        suggestion = next((spot for spot in DEFAULT_GAP_SPOTS if spot["title"] == req.title and spot["time"] == t_str), {})
        minutes = req.duration_minutes or gap_duration_minutes(req.subtitle) or suggestion.get("durationMinutes")
        subtitle = gap_subtitle(req.subtitle or "顺路轻去处", minutes)
        new_card_id = f"evt_gap_{uuid4().hex}"
        new_card = {
            "id": new_card_id,
            "category": "EXPLORE",
            "themeKey": "explore",
            "lifecycleStage": "CONFIRMED",
            "time": t_str,
            "scheduleDate": date_key,
            "durationMinutes": minutes,
            "_sortMin": extract_time_minutes(t_str)[1],
            "title": req.title,
            "subtitle": subtitle,
            "badge": "补白已定",
            "connectorToNext": {"connectorState": "NORMAL_SOLID", "label": "准时衔接下一程"},
            "_connectorLocked": True,
            "entities": ["线间补白", t_str, "顺路推荐"],
            "detailBlocks": ["EXPLORE_ROUTE_CARD"],
            "exploreMeta": {
                "tripTitle": req.title,
                "duration": duration_label(minutes),
                "note": subtitle,
                "stops": [{"time": t_str, "name": req.title, "dist": "当前附近", "note": subtitle}],
                "currentStopIdx": 0,
            },
        }
        if req.place_id:
            state.setdefault("homePlaces", {})[new_card_id] = {
                "placeId": req.place_id,
                "name": req.title,
                "address": req.venue_address or "",
                "source": "amap",
            }
        adopted = list(state.get("adoptedEvents") or [])
        adopted.append(new_card)
        state["adoptedEvents"] = adopted

    elif act == "apply_plan_b":
        card_id = req.card_id or "evt_travel_outbound"
        ov = overrides.setdefault(card_id, {})
        ov["alertResolved"] = True
        state["simulatedAlertCardId"] = None
        if req.choice == "replace_indoor":
            venue = (req.venue_name or "附近室内美术馆").strip()
            addr = (req.venue_address or "").strip()
            ov["title"] = f"{venue}（B 计划 · 室内）"
            ov["subtitle"] = f"已避雨切换室内 · {addr}" if addr else "已避雨切换室内备选"
            ov["badge"] = "B 计划已定"
            ov["isOutdoor"] = False
            ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": "已切换室内避雨方案"}
            if req.place_id:
                state.setdefault("homePlaces", {})[card_id] = {
                    "placeId": req.place_id,
                    "name": venue,
                    "address": addr,
                    "source": "amap",
                }
        elif req.choice == "shift_time":
            current_doc = build_home_sdui(conn, agent_hub, user_id, live=live, home_context=home_context)
            card = next((e for e in current_doc["events"] if e["id"] == card_id), None)
            shift_min = req.shift_minutes or 60
            if card:
                shifted = shift_schedule(card, event_day(card, day), shift_min)
                if shifted:
                    ov.update(shifted)
            ov["badge"] = "已顺延"
            ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": f"B 计划已生效 · 已顺延 {shift_min}m"}
        elif req.choice in ("switch_hsr", "switch_transport"):
            ov["selectedPlanIdx"] = 1
            ov["lifecycleStage"] = "CONFIRMED"
            if state["showcaseMode"] or card_id == "evt_travel_outbound":
                backup = _default_travel_plans()[1]
                ov.update(time=backup["dep"], endTime=backup["arr"], endsAt=None, scheduledAt=None, scheduleDate=date_key)
                ov["title"] = "北京 → 上海 · 复兴号 G14"
                ov["subtitle"] = "北京南站 · 05车 08F · 准点 99%"
            else:
                ov["subtitle"] = "已切换准点高铁备选方案"
            ov["badge"] = "已改签"
            ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": "高铁准点抵沪 · 赴宴充裕"}
        else:
            ov["connectorToNext"] = {"connectorState": "NORMAL_SOLID", "label": "B 计划已生效 · 晚宴延至 19:30"}
            din_ov = overrides.setdefault("evt_dining_bund", {})
            din_ov.update(time="19:30", endsAt=None, scheduledAt=None, scheduleDate=date_key)
            din_ov["subtitle"] = "已自动顺延 · 包厢已留座至 19:45"

    elif act == "toggle_checklist":
        if not req.card_id or req.item_idx is None:
            raise HTTPException(422, "缺少 card_id 或 item_idx")
        ov = overrides.setdefault(req.card_id, {})
        done_map = ov.setdefault("checklistDone", {})
        key = str(req.item_idx)
        done_map[key] = not bool(done_map.get(key, False))

    elif act == "toggle_note":
        if not req.card_id or req.item_idx is None:
            raise HTTPException(422, "缺少 card_id 或 item_idx")
        ov = overrides.setdefault(req.card_id, {})
        done_map = ov.setdefault("notesDone", {})
        key = str(req.item_idx)
        default_val = True if (req.card_id == "evt_morning_prep" and req.item_idx == 0) else False
        done_map[key] = not bool(done_map.get(key, default_val))

    elif act == "dismiss_misjudgment":
        if not req.card_id:
            raise HTTPException(422, "缺少 card_id")
        dismissed = list(state.get("dismissedIds") or [])
        if req.card_id not in dismissed:
            dismissed.append(req.card_id)
        state["dismissedIds"] = dismissed
        if req.card_id == "evt_joke_paris":
            state["simulatedJoke"] = False
        if not state["showcaseMode"]:
            orig_text = (target.get("originalText") or target.get("title") or "") if target else ""
            chat_id = req.source_chat_id or (target.get("sourceChatId") if target else None)
            sender = req.sender or (target.get("sender") if target else None)
            reason = req.reason or "not_my_schedule"
            conn.execute(
                "INSERT INTO home_feedback(id,user_id,card_id,source_event_id,source_chat_id,sender,action,reason,original_text,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()),
                    user_id,
                    req.card_id,
                    target.get("sourceEventId") if target else None,
                    chat_id,
                    sender,
                    act,
                    reason,
                    orig_text,
                    int(time.time()),
                ),
            )
            apply_noise_learning(
                conn,
                user_id,
                orig_text,
                source_chat_id=chat_id,
                sender=sender,
                reason=reason,
                sign=1,
            )

    elif act == "undo_dismiss":
        if not req.card_id:
            raise HTTPException(422, "缺少 card_id")
        state["dismissedIds"] = [cid for cid in (state.get("dismissedIds") or []) if cid != req.card_id]
        row = conn.execute(
            "SELECT id, original_text, source_chat_id, sender, reason FROM home_feedback "
            "WHERE user_id=? AND card_id=? ORDER BY created_at DESC LIMIT 1",
            (user_id, req.card_id),
        ).fetchone()
        if row:
            apply_noise_learning(
                conn,
                user_id,
                row["original_text"] or "",
                source_chat_id=row["source_chat_id"],
                sender=row["sender"],
                reason=row["reason"] or "",
                sign=-1,
            )
            conn.execute("DELETE FROM home_feedback WHERE id=?", (row["id"],))

    elif act == "simulate_scenario":
        sc = req.scenario
        if sc == "exit_showcase":
            state = state.get("liveState", state if not state.get("showcaseMode") else default_user_state())
        elif sc in ("load_showcase", "reset_showcase", "sms_ticket", "emergency_alert", "joke_misjudgment", "reset_flight_proposal"):
            saved_live = state.get("liveState") if state.get("showcaseMode") else state
            if not state.get("showcaseMode") or sc in ("load_showcase", "reset_showcase"):
                state = default_user_state()
                state.update(showcaseMode=True, dayModeOverride="ACTIVE_TIMELINE", liveState=saved_live or default_user_state())
                overrides = state["cardOverrides"]
        if sc == "sms_ticket":
            state["showcaseMode"] = True
            state["dayModeOverride"] = "ACTIVE_TIMELINE"
            state["simulatedSmsTicket"] = True
            overrides.pop("evt_travel_outbound", None)
        elif sc == "emergency_alert":
            state["showcaseMode"] = True
            state["dayModeOverride"] = "ACTIVE_TIMELINE"
            state["simulatedAlertCardId"] = "evt_travel_outbound"
            overrides.get("evt_travel_outbound", {}).pop("connectorToNext", None)
        elif sc == "joke_misjudgment":
            state["dayModeOverride"] = "ACTIVE_TIMELINE"
            state["simulatedJoke"] = True
            state["dismissedIds"] = [i for i in state.get("dismissedIds", []) if i != "evt_joke_paris"]
        elif sc == "reset_flight_proposal":
            state["simulatedSmsTicket"] = False
            overrides.pop("evt_travel_outbound", None)

    if showcase is not None:
        showcase["liveState"] = state
    save_user_state(conn, user_id, showcase or state)
    return build_home_sdui(conn, agent_hub, user_id, live=live, home_context=home_context)


def install_home_sdui(app, main_module) -> None:
    router = APIRouter(prefix="/v1/home", tags=["Home AuraFlow SDUI"])

    def _open_conn():
        conn = sqlite3.connect(main_module.database_path(), timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @router.get("/sdui")
    async def get_home_sdui(request: Request, live: bool = False, follow: bool = False, user=Depends(main_module.short_session_user)):
        ctx = getattr(request.app.state, "home_context", None)

        def current_document(conn, hub):
            use_live = not load_user_state(conn, user["id"])["showcaseMode"] if follow else live
            return build_home_sdui(conn, hub, user["id"], live=use_live, home_context=ctx)

        hub = getattr(request.app.state, "agent_hub", None)
        if hub is not None:
            async with hub.lock(user["id"]):
                await hub.restore_existing(user["id"])
                with closing(_open_conn()) as conn, conn:
                    return current_document(conn, hub)
        with closing(_open_conn()) as conn, conn:
            return current_document(conn, None)

    @router.post("/sdui/actions")
    async def post_home_sdui_action(
        body: HomeSduiAction,
        request: Request,
        live: bool = False,
        user=Depends(main_module.short_session_user),
    ):
        ctx = getattr(request.app.state, "home_context", None)
        hub = getattr(request.app.state, "agent_hub", None)
        if hub is not None:
            async with hub.lock(user["id"]):
                await hub.restore_existing(user["id"])
                with closing(_open_conn()) as conn, conn:
                    conn.execute("BEGIN IMMEDIATE")
                    return apply_home_action(conn, hub, user["id"], body, live=live, home_context=ctx)
        with closing(_open_conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            return apply_home_action(conn, None, user["id"], body, live=live, home_context=ctx)

    @router.get("/sdui/feedback")
    def list_home_feedback(user=Depends(main_module.session_user), conn=Depends(main_module.db)):
        rows = conn.execute(
            "SELECT id, card_id, source_event_id, source_chat_id, sender, action, reason, original_text, created_at "
            "FROM home_feedback WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
            (user["id"],),
        ).fetchall()
        return {"items": [dict(r) for r in rows]}

    app.include_router(router)
    from .auraflow_routes import install
    install(app, main_module, _open_conn)
