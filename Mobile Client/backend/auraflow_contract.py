"""Wire representations for the AuraFlow 1.2 home and event-detail endpoints."""
from datetime import datetime, time, timedelta
import re
from urllib.parse import quote

from .home_timing import ZONE, ZONE_LABEL, event_bounds, event_day, event_time, timing

THEMES = {"TRAVEL": "TRAVEL_CYAN", "DINING": "DINING_AMBER", "SHOPPING": "SHOPPING_EMERALD",
          "EXPLORE": "EXPLORE_TEAL", "OFFICE": "OFFICE_VIOLET"}
CONFIRM = {"TRAVEL": "BOOK_FLIGHT_TICKET", "DINING": "RESERVE_TABLE", "SHOPPING": "CLAIM_COUPON"}
_RAIL_RE = re.compile(r"(?<![A-Z0-9])([GDCZTK]\d{1,4})(?![A-Z0-9])", re.I)
_FLIGHT_RE = re.compile(r"(?<![A-Z0-9])((?:MU|CA|CZ|HU|FM|HO|MF|ZH|3U|SC|9C|GS|KN|EU|TV|GJ|JD)\d{3,4})(?![A-Z0-9])", re.I)


def pool(doc):
    events = list(doc["events"])
    seen = {c["id"] for c in events}
    for item in doc["archivedEvents"]:
        if item["id"] not in seen:
            events.append(item)
            seen.add(item["id"])
    relay = doc.get("crossDayRelay")
    if relay and relay["id"] not in seen:
        events.append(relay)
    return events


def source_view(card):
    names = {"eventId": "sourceEventId", "revision": "sourceEventRevision", "receiptEventId": "ticketSourceEventId",
             "workId": "sourceWorkId", "taskId": "sourceTaskId"}
    return {key: card[field] for key, field in names.items() if card.get(field) is not None}


def checklist(card):
    if card.get("checklist"):
        return [{"itemId": i["id"], "label": i["name"], "checked": i["done"],
                 "subText": " · ".join(filter(None, [i.get("floor"), i.get("save")]))} for i in card["checklist"]]
    return [{"itemId": "note-" + str(idx), "label": note["text"], "checked": note["done"], "subText": ""}
            for idx, note in enumerate(card.get("notes", []))]


def build_deep_links(card, day, places=None):
    """Build safe structured deepLinks (AMap nav, system calendar, rail/flight lookup)."""
    places = places or {}
    links = []
    seen_types = set()

    # Preserve normalized links from TravelAgent first
    for item in (card.get("deepLinks") or []):
        if isinstance(item, dict) and item.get("type") and item.get("uri"):
            links.append({
                "type": item["type"],
                "label": item.get("label") or item["type"],
                "uri": item["uri"],
                "fallbackUrl": item.get("fallbackUrl") or item.get("fallback_url") or "",
            })
            seen_types.add(item["type"])

    details = card.get("scheduleDetails") or {}
    place_entry = places.get(card["id"]) if isinstance(places, dict) else None
    place_name = (
        (place_entry or {}).get("name")
        or details.get("place")
        or details.get("origin")
        or details.get("destination")
        or (card.get("plans")[card.get("selectedPlanIdx", 0)].get("name")
            if card.get("plans") and card.get("category") == "DINING" and 0 <= card.get("selectedPlanIdx", 0) < len(card.get("plans"))
            else None)
    )
    city = card.get("city") or details.get("city") or ""

    if place_name and "AMAP_NAV" not in seen_types:
        q_name = quote(str(place_name), safe="")
        q_city = quote(str(city), safe="")
        links.append({
            "type": "AMAP_NAV",
            "label": f"高德导航 · {str(place_name)[:14]}",
            "uri": f"androidamap://poi?sourceApplication=ScreenMind&keywords={q_name}",
            "fallbackUrl": f"https://uri.amap.com/search?keyword={q_name}" + (f"&city={q_city}" if q_city else ""),
        })
        seen_types.add("AMAP_NAV")

    start, end = event_bounds(card, day)
    if start is not None and "CALENDAR_INSERT" not in seen_types:
        begin_ms = int(start.timestamp() * 1000)
        end_ms = int((end or (start + timedelta(minutes=60))).timestamp() * 1000)
        q_title = quote(str(card.get("title") or "日程"), safe="")
        q_loc = quote(str(place_name or card.get("subtitle") or ""), safe="")
        work_id = card.get("sourceWorkId")
        links.append({
            "type": "CALENDAR_INSERT",
            "label": "写入系统日历",
            "uri": f"content://com.android.calendar/events?title={q_title}&beginTime={begin_ms}&endTime={end_ms}&eventLocation={q_loc}",
            "fallbackUrl": f"/v1/agent/works/{work_id}/action-proposals" if work_id else "",
        })
        seen_types.add("CALENDAR_INSERT")

    service_blob = " ".join(filter(None, (details.get("service"), card.get("title"), card.get("originalText"))))
    if card.get("category") == "TRAVEL":
        rail_m = _RAIL_RE.search(service_blob)
        flight_m = _FLIGHT_RE.search(service_blob)
        if rail_m and "RAIL_LOOKUP" not in seen_types:
            code = rail_m.group(1).upper()
            links.append({
                "type": "RAIL_LOOKUP",
                "label": f"查询车次 {code}",
                "uri": f"https://www.12306.cn/index/index.html?train={quote(code, safe='')}",
                "fallbackUrl": f"https://m.12306.cn/mormhweb/?train={quote(code, safe='')}",
            })
            seen_types.add("RAIL_LOOKUP")
        elif flight_m and "FLIGHT_LOOKUP" not in seen_types:
            code = flight_m.group(1).upper()
            links.append({
                "type": "FLIGHT_LOOKUP",
                "label": f"查询航班 {code}",
                "uri": f"https://www.variflight.com/flight/fnum/{quote(code, safe='')}.html",
                "fallbackUrl": f"https://www.variflight.com/flight/fnum/{quote(code, safe='')}.html",
            })
            seen_types.add("FLIGHT_LOOKUP")

    return links


def card_view(card, day, now):
    category = card.get("category", "OFFICE")
    stage = card.get("lifecycleStage", "ARCHIVED")
    theme = THEMES.get(category, "GENERIC_SILVER")
    proposal = stage == "PROPOSAL"
    eid = card["id"]
    stamp = event_time(card, day) if not card.get("allDay") else None
    items = checklist(card)
    badge = {"type": "CTA_PILL" if proposal else "STATUS_TEXT", "text": card.get("badge", "已结束")}
    if not proposal and category == "SHOPPING" and items:
        badge.update(type="PROGRESS_RING", current=sum(i["checked"] for i in items), total=len(items))
    elif stage == "CONFIRMED" and category == "TRAVEL" and stamp and (card.get("scheduleDetails") or {}).get("kind") != "lodging":
        kind = (card.get("scheduleDetails") or {}).get("kind")
        badge.update(type="COUNTDOWN_TAG", targetIso=stamp.isoformat(), prefix="抵达" if kind == "arrival" else "出发")
    elif category == "EXPLORE" and card.get("exploreMeta"):
        badge.update(type="DISTANCE_TAG", text=card["exploreMeta"]["duration"], icon="WALK")
    reminder = card.get("reminderStrip") or {}
    prep = None
    if reminder.get("text") and not reminder.get("dismissed") and stamp and timedelta(0) <= stamp - now <= timedelta(hours=12):
        icon = "WEATHER" if any(k in reminder["text"] for k in ("雨", "雪", "大风", "带伞", "雷")) else "PREPARATION"
        prep = {"id": "rem_" + eid, "iconType": icon, "text": reminder["text"], "dismissible": True}
    route = {"screen": "EVENT_DETAIL", "eventId": eid, "themeToken": theme, "previewTitle": card["title"],
             "previewTime": card.get("time", ""), "sharedTransitionKey": "card_container_" + eid,
             "initialMode": "ARCHIVE_READONLY" if stage == "ARCHIVED" else "PROPOSAL_DECISION" if proposal else "CONFIRMED_HOLO"}
    view = {"eventId": eid, "tripGroupId": card.get("tripGroupId"), "timeDisplay": card.get("time", ""),
            "category": category, "lifecycleStage": stage, "themeToken": theme, "title": card["title"],
            "subtitle": card.get("subtitle", card.get("summary", "")), "rightBadge": badge,
            "isDismissible": proposal, "sourceHint": card.get("subtitle") if proposal and card.get("sourceEventId") else None,
            "prepReminder": prep, "detailRoute": route, "connectorToNext": None,
            "timing": timing(card, day), "source": source_view(card)}
    if schedule := card.get("scheduleDetails"):
        view["scheduleDetails"] = schedule
    if active_alert := card.get("activeAlert"):
        view["activeAlert"] = active_alert
    return view


def explore_view(doc, index):
    weather = doc["weatherContext"]
    choices = doc["explorePresets"].get(weather["mode"], [])
    plan = None
    if choices:
        p = choices[index % len(choices)]
        duration, _, distance = p["duration"].partition(" · ")
        plan = {"planId": p["id"], "themeTitle": p["title"], "vibeTag": p["tag"], "totalDurationText": duration,
                "totalDistanceText": distance, "themeToken": THEMES["EXPLORE"],
                "stops": [{"timeHint": s["time"], "name": s["name"], "tag": s["note"]} for s in p["stops"]]}
    return {"weatherContext": {"conditionIcon": weather["mode"], "tempText": weather["label"],
                               "headline": weather["city"]}, "currentPlan": plan, "refreshToken": plan["planId"] if plan else None}


def home_now(doc):
    now = datetime.now(ZONE)
    return now.replace(hour=12, minute=16, second=0, microsecond=0) if doc["showcaseMode"] else now


def _showcase_plan_b_options(card_id):
    return [
        {
            "id": "switch_hsr",
            "actionId": "APPLY_PLAN_B",
            "title": "改签高铁复兴号 G14（准点率 99%）",
            "subtitle": "北京南站 12:00 → 上海虹桥 16:18 · 赴宴充裕",
            "kind": "switch_transport",
            "payload": {"eventId": card_id, "choice": "switch_hsr"},
        },
        {
            "id": "shift_dinner",
            "actionId": "APPLY_PLAN_B",
            "title": "晚宴顺延至 19:30（保留外滩包厢）",
            "subtitle": "自动通知同行人并顺延包厢留座至 19:45",
            "kind": "shift_time",
            "payload": {"eventId": card_id, "choice": "shift_dinner"},
        },
    ]


def timeline(doc, day, state, now=None):
    now = now or home_now(doc)
    today = now.astimezone(ZONE).date()

    def belongs(card):
        start_day = event_day(card, today)
        if day == start_day:
            return True
        if day < start_day:
            return False
        _, end = event_bounds(card, start_day)
        if end is None:
            return False
        return day < end.date() if card.get("allDay") else end > datetime.combine(day, time.min, ZONE)

    dated = [c for c in pool(doc) if belongs(c)]
    cards = [c for c in dated if c.get("lifecycleStage") != "ARCHIVED"]

    def order(card):
        start = event_time(card, event_day(card, today))
        return not card.get("allDay"), start or datetime.max.replace(tzinfo=ZONE), card["id"]

    cards.sort(key=order)
    archived = [c for c in dated if c.get("lifecycleStage") == "ARCHIVED"]
    daily = state.get("days", {}).get(day.isoformat(), {})
    mode = daily.get("mode") or (doc["dayMode"] if doc["dayModeOverride"] != "AUTO" and day == today else None)
    mode = mode or ("ACTIVE_TIMELINE" if cards else "EMPTY_EXPLORE")
    if mode == "ACTIVE_TIMELINE" and not cards:
        mode = "EMPTY_EXPLORE"
    relay = doc.get("crossDayRelay")
    parent = None
    if relay:
        if relay.get("parentEventId"):
            parent = next((c for c in doc["events"] if c["id"] == relay["parentEventId"]), None)
        if parent is None:
            parent = next((c for c in doc["events"] if c["category"] == "TRAVEL" and
                           ((relay.get("sourceEventId") and c.get("sourceEventId") == relay["sourceEventId"]) or
                            (doc["showcaseMode"] and c["id"] == "evt_travel_outbound"))), None)
    group = (parent.get("tripGroupId") or ("trip_" + parent["id"])) if parent else None
    views = [card_view(c, event_day(c, today), now) for c in cards] if mode == "ACTIVE_TIMELINE" else []
    if group:
        for v in views:
            if v["eventId"] in (parent["id"], relay["id"]):
                v["tripGroupId"] = group

    focus = None
    if views and day == today:
        ongoing = None
        upcoming = None
        for index, card in enumerate(cards):
            if card.get("allDay"):
                continue
            start, end = event_bounds(card, event_day(card, today))
            if start and end and start <= now < end and card["lifecycleStage"] == "CONFIRMED":
                ongoing = (index, end)
                break
            if upcoming is None and start and start >= now:
                upcoming = (index, start)
        choice = ongoing or upcoming
        if choice:
            index, target = choice
            focus = views.pop(index)
            card = cards[index]
            items = checklist(card)
            progress = sum(i["checked"] for i in items) / len(items) if items else 0.0
            focus.update(timeStatus="IN_PROGRESS" if ongoing else "UPCOMING",
                         statusLabel="进行中" if ongoing else "即将开始",
                         countdownTargetIso=target.isoformat(), progressRatio=progress,
                         primaryMeta=card.get("entities", [])[:3],
                         quickCta={"label": "查看方案" if focus["isDismissible"] else "查看详情",
                                   "routeTarget": "DETAIL_PROPOSAL" if focus["isDismissible"] else "DETAIL_HOLO"})
    by_id = {c["id"]: c for c in cards}
    original_next = {a["id"]: b["id"] for a, b in zip(doc["events"], doc["events"][1:])}
    has_active_alert = bool(focus and focus.get("activeAlert"))
    for current, following in zip(views, views[1:]):
        c = by_id[current["eventId"]]
        raw = c.get("connectorToNext")
        if raw and raw.get("targetEventId", original_next.get(c["id"])) != following["eventId"]:
            raw = None
        conn = {"style": "NORMAL_SOLID", "label": ""}
        if raw:
            style = raw["connectorState"]
            conn.update(style=style, label=raw["label"])
            if style == "CONFLICT_DASHED":
                conn["quickFixAction"] = {"actionId": "SHIFT_EVENT_TIME", "buttonText": raw.get("actionLabel", "顺延 30 分钟"),
                                          "payload": {"targetEventId": following["eventId"], "shiftMinutes": 30}}
            elif style == "GAP_SUGGESTION":
                conn["suggestions"] = raw.get("gapSpots", [])
                if "gapMinutes" in raw:
                    conn["gapMinutes"] = raw["gapMinutes"]
                elif raw.get("gapHours"):
                    conn["gapMinutes"] = round(float(raw["gapHours"].rstrip("h")) * 60)
            elif style == "ALERT_PULSE":
                has_active_alert = True
                plan_b_options = raw.get("planBOptions")
                if plan_b_options is None:
                    plan_b_options = _showcase_plan_b_options(c["id"]) if doc["showcaseMode"] else []
                conn.update(
                    severity=raw.get("severity", "HIGH"),
                    alertType=raw.get("alertType", "DELAY"),
                    planBOptions=plan_b_options,
                )
        current["connectorToNext"] = conn
        if current.get("activeAlert"):
            has_active_alert = True

    if views and views[-1].get("activeAlert"):
        has_active_alert = True

    archive_views = [dict(card_view(c, event_day(c, today), now), summaryTag=c.get("summary", "已结束")) for c in archived]
    anchors = []
    if group and parent in cards and event_day(relay, today) != day and mode == "ACTIVE_TIMELINE":
        anchors.append({"tripGroupId": group, "targetDate": event_day(relay, today).isoformat(),
                        "targetDateDisplay": relay["time"], "title": relay["title"],
                        "hintText": relay["subtitle"], "targetEventId": relay["id"]})

    # Live Mascot State derivation for AuraFlow header (Android + Web Studio)
    running_tasks = int((doc.get("stats") or {}).get("runningTaskCount") or 0)
    if has_active_alert:
        mascot_state = "ALERTING"
    elif running_tasks > 0:
        mascot_state = "THINKING"
    elif mode == "REST_MODE":
        mascot_state = "SLEEPING"
    else:
        mascot_state = "LISTENING"

    pill = {
        "serviceState": "ALERT_ACTIVE" if has_active_alert else "AGENT_THINKING" if running_tasks else "IDLE_LISTENING",
        "statusText": "监测到行程预警 · B 计划就绪" if has_active_alert else "云端 SuperAgent 推理中" if running_tasks else "灵枢静默感知中",
        "accentToken": "ALERT_CRIMSON" if has_active_alert else "TRAVEL_CYAN",
        "linkedEventId": None,
    }
    return {"schemaVersion": "1.2", "date": day.isoformat(), "timezone": ZONE_LABEL, "dayMode": mode,
            "summary": {"scheduledCount": len(cards), "pendingCount": sum(c["lifecycleStage"] == "PROPOSAL" for c in cards),
                        "completedCount": len(archived)},
            "simulatedAt": now.isoformat() if doc["showcaseMode"] else None,
            "ambientHeader": {"dateDisplay": f"{day.month}月{day.day}日 · 周{'一二三四五六日'[day.weekday()]}",
                              "weatherSummary": doc["weatherContext"]["label"],
                              "mascotState": mascot_state,
                              "capturePill": pill},
            "archivedSection": {"count": len(archive_views), "items": archive_views}, "nowFocusCard": focus, "timelineEvents": views,
            "multiDayAnchors": anchors,
            "exploreCard": explore_view(doc, daily.get("exploreIndex", doc["exploreIndex"])) if mode == "EMPTY_EXPLORE" else None}


def detail(card, doc, edits=None, capabilities="NATIVE_V1", places=None):
    edits = edits or {}
    stage, cat = card.get("lifecycleStage", "ARCHIVED"), card.get("category", "OFFICE")
    theme = THEMES.get(cat, "GENERIC_SILVER")
    day = event_day(card, home_now(doc).date())
    blocks = []

    def add(kind, data):
        blocks.append({"blockId": card["id"] + ":" + kind, "blockType": kind, "data": data})

    base = {"title": card["title"], "subtitle": card.get("subtitle", card.get("summary", "")), "badgeText": card.get("badge", "已归档")}
    plans = card.get("plans", [])
    if "budget" in edits:
        plans = [p for p in plans if p["price"] <= edits["budget"]]
    selected = edits.get("selectedPlanId")
    original = card.get("plans", [])
    idx = card.get("selectedPlanIdx", 0)
    if selected not in {p["id"] for p in plans}:
        preferred = original[idx]["id"] if 0 <= idx < len(original) else None
        selected = preferred if any(p["id"] == preferred for p in plans) else next((p["id"] for p in plans), None)
    selected_plan = next((p for p in original if p["id"] == selected), {})
    if stage == "PROPOSAL" and card.get("entities"):
        add("ENTITY_CHIP_BAR", {"entities": [{"label": e} for e in card["entities"]], "values": edits})
    if stage == "PROPOSAL" and plans and cat == "TRAVEL":
        reverse = card.get("direction") == "return"
        origin = {"code": "PEK", "name": "北京首都", "lat": 40.0799, "lng": 116.6031}
        destination = {"code": "SHA", "name": "上海虹桥", "lat": 31.1979, "lng": 121.3363}
        add("MAP_TRAVEL_TRAJECTORY", {"defaultViewMode": "CORRIDOR", "viewModes": [{"key": "CORRIDOR", "label": "城际走廊"}],
            "origin": destination if reverse else origin, "destination": origin if reverse else destination,
            "routes": [{"routeId": p["id"], "linkedPlanIds": [p["id"]], "transportMode": "HSR" if p["mode"] == "rail" else "FLIGHT",
                        "arcCurvature": -.18 if p["mode"] == "rail" else .28, "durationText": p["modeText"], "colorToken": theme} for p in plans],
            "intermodalLegs": []})
    if stage == "PROPOSAL" and plans and cat == "DINING":
        friends = doc["diningFriends"]
        venues = [(31.2368, 121.4865), (31.2280, 121.4547), (31.2186, 121.4278)]
        points = [(31.1979, 121.3363), (31.2397, 121.4998), (31.2244, 121.4450), (31.2082, 121.4720)]
        add("MAP_DINING_ISOCHRONE", {"centroid": {"label": "同行人中心", "lat": 31.23, "lng": 121.47},
            "rings": [{"minutes": m, "radiusMeters": r} for m, r in [(15, 2500), (30, 5500), (45, 9000)]],
            "participants": [{"id": str(i), "name": f["name"], "avatarTag": f["short"], "lat": pt[0], "lng": pt[1]}
                             for i, (f, pt) in enumerate(zip(friends, points))],
            "venues": [{"venueId": p["id"], "linkedPlanId": p["id"], "name": p["name"], "lat": venues[original.index(p)][0],
                        "lng": venues[original.index(p)][1], "avgTransitMinutes": p["avgCommute"],
                        "commuteByParticipant": {str(i): m for i, m in enumerate(p["commutes"])}} for p in plans]})
    if card.get("priceHistory"):
        history = card["priceHistory"]
        add("CHART_PRICE_TREND", {"currency": "¥", "itemName": card["title"], "currentPrice": history[-1]["price"],
            "historicalLowest": min(p["price"] for p in history), "series": [dict(p, platform=p["tag"]) for p in history]})
    if card.get("checklist"):
        items = card["checklist"]
        add("MAP_INDOOR_ROUTE", {"venueName": card["title"], "floors": list(dict.fromkeys(i["floor"] for i in items)),
            "stops": [{"order": n + 1, "floor": i["floor"], "shopName": i["name"], "couponTag": i["save"],
                       "xRatio": .25 + n * .2, "yRatio": .65 - n * .15} for n, i in enumerate(items)]})
    if card.get("exploreMeta"):
        add("MAP_CITYWALK_PATH", card["exploreMeta"])
    if stage == "PROPOSAL" and plans:
        add("PLAN_DECK_CAROUSEL", {"selectionKey": "selectedPlanId", "plans": [
            {"planId": p["id"], "isRecommended": n == 0, "title": p.get("carrier") or p.get("name"),
             "subtitle": p.get("modeText") or p.get("address"), "priceText": "¥" + str(p["price"]),
             "scoreRing": {"value": p.get("punctuality", p.get("match")), "label": "准点率" if cat == "TRAVEL" else "匹配度", "unit": "%"},
             "highlights": [p["note"]], "dockOverrideLabel": "确认 · ¥" + str(p["price"])} for n, p in enumerate(plans)]})
    if stage == "CONFIRMED" and doc["showcaseMode"] and cat in CONFIRM:
        p = selected_plan
        add("HOLO_3D_PASS_CARD", {"passVariant": {"TRAVEL": "BOARDING_PASS", "DINING": "DINING_RESERVATION", "SHOPPING": "SHOPPING_COUPON"}[cat],
            "themeToken": theme, "issuer": "本地模拟服务", "statusChip": base["badgeText"],
            "heroLeft": {"primary": p.get("depHub") or p.get("name") or card["title"]}, "heroRight": {"primary": p.get("arrHub") or p.get("room") or ""},
            "metaGrid": [{"label": k, "value": p[v]} for k, v in [("班次", "carrier"), ("座位", "seat"), ("登机口", "gate"), ("门店", "address")] if v in p],
            "barcode": {"format": "QR_CODE", "payload": "DEMO:" + card["id"], "hintText": "模拟凭证"}})
    if schedule := card.get("scheduleDetails"):
        add("SCHEDULE_OVERVIEW", {**schedule, "timing": timing(card, day)})
    elif checklist(card):
        add("INTERACTIVE_CHECKLIST", {"syncTarget": "HOME_PROGRESS_RING", "title": "事项清单", "items": checklist(card), "readOnly": stage == "ARCHIVED"})
    deep_links = build_deep_links(card, day, places=places)
    if deep_links:
        add("DEEP_LINK_ACTIONS", {"actions": deep_links})
    add("SUMMARY_KV_CARD", {"title": card["title"], "summary": base["subtitle"], "entries": [{"label": "状态", "value": base["badgeText"]}]})
    if capabilities != "NATIVE_V1":
        blocks = [b for b in blocks if b["blockType"] == "SUMMARY_KV_CARD"]
    dock = None
    if stage == "PROPOSAL" and not card.get("sourceWorkId") and (not original or plans):
        dock = {"dockType": "SLIDE_CONFIRM_BAR", "label": "确认方案" if plans else "确认事项",
                "actionId": CONFIRM.get(cat, "CONFIRM_EVENT") if doc["showcaseMode"] else "CONFIRM_EVENT", "requiresPlanId": bool(original)}
    elif stage == "CONFIRMED":
        dock = {"dockType": "DUAL_ACTION_BAR", "label": "查看详情", "actions": deep_links[:2]}
    return {"schemaVersion": "1.2", "eventId": card["id"], "category": cat, "lifecycleStage": stage, "themeToken": theme,
            "header": base, "source": source_view(card), "timing": timing(card, day),
            "deepLinks": deep_links,
            "stateBindings": {"selectedPlanId": selected, **{k: v for k, v in edits.items() if k != "selectedPlanId"}},
            "detailBlocks": blocks, "stickyDock": dock}
