"""Read-only presentation shared by the authenticated web and Android plan decks."""
from typing import Literal
from pydantic import Field
from .agents.party import PartyState, money, party_time_label, responsibility_label
from .agents.travel import TravelState, _fmt_dt, _leg_direction_label, _leg_mode_label, _leg_status_label
from .models import ActionInput, Identifier, ShortText, StrictModel, TaskInput
from .store import DomainError


class PlanOpinion(StrictModel):
    event_id: Identifier
    card_id: Identifier
    version: int = Field(ge=0)
    text: ShortText
    mode: Literal["confirmed", "candidate"]
    task_id: Identifier | None = None
    revision: int | None = Field(default=None, ge=1)
    card_version: int | None = Field(default=None, ge=1)


def row(label, value, tone="neutral"):
    return {"label": label, "value": value, "tone": tone}


def card(key, title, value, detail="", rows=(), segments=(), tone="neutral"):
    return {"id": key, "title": title, "value": value, "detail": detail,
            "rows": list(rows), "segments": list(segments), "tone": tone}


def party_cards(data, scheduled_at=None, restaurant=None):
    plan = PartyState.model_validate(data)
    people = {p.id: p for p in plan.participants}
    groups = [(label, tone, [p.name for p in people.values() if p.status == status])
              for status, label, tone in (
                  ("attending", "参加", "positive"),
                  ("tentative", "待确认", "attention"),
                  ("declined", "退出", "muted"))]
    count = len(groups[0][2])
    venue_rows = [row("时间", party_time_label(plan.time, scheduled_at))]
    if restaurant:
        venue_rows.append(row("地点来源", "高德地图"))
        if restaurant.get("address"):
            venue_rows.append(row("地址", restaurant["address"]))
        if restaurant.get("walk_seconds") is not None:
            minutes = (restaurant["walk_seconds"] + 59) // 60
            venue_rows.append(row("从集合点步行", f"约 {minutes} 分钟" if minutes else "就在集合点旁"))
        if restaurant.get("cost_yuan") is not None:
            venue_rows.append(row("参考人均", f"{restaurant['cost_yuan']:g} 元"))
    overview = card("venue", "聚会安排", plan.location, rows=venue_rows)
    attendees = card("attendees", "参与情况", f"{count} 人参加",
                     rows=[row(label, "、".join(names), tone) for label, tone, names in groups if names],
                     segments=[{"label": label, "count": len(names), "tone": tone}
                               for label, tone, names in groups if names], tone="positive")
    costs = []
    if plan.fixed_cost_cents is not None:
        costs.append(row("固定总价", "¥" + money(plan.fixed_cost_cents)))
    if plan.budget_per_person_cents is not None:
        costs.append(row("人均预算", "¥" + money(plan.budget_per_person_cents)))
    estimate = "¥" + money(plan.fixed_cost_cents, count) if count and plan.fixed_cost_cents is not None else "待估算"
    budget = card("budget", "人均费用", estimate, "按确定参加者平摊固定总价", costs, tone="attention")
    responsibilities = []
    for item in plan.responsibilities:
        owner = people.get(item.owner_id)
        title = responsibility_label(item.title)
        if item.status == "completed":
            responsibilities.append(row(title, f"{owner.name} · 已完成" if owner else "已完成", "positive"))
        elif not owner or owner.status == "declined":
            responsibilities.append(row(title, "待重新分配", "attention"))
        elif owner.status == "tentative":
            responsibilities.append(row(title, f"{owner.name} · 需备用负责人", "attention"))
        else:
            responsibilities.append(row(title, f"{owner.name} · 待完成"))
    done = sum(item.status == "completed" for item in plan.responsibilities)
    duties = card("duties", "分工进度", f"{done} / {len(responsibilities)} 已完成" if responsibilities else "待添加分工",
                  rows=responsibilities)
    return [overview, attendees, budget, duties]


def travel_cards(data, mcp_enrichment=None):
    trip = TravelState.model_validate(data)
    route = f"{trip.origin_city} → {' → '.join(trip.destinations)}"
    span = f"{trip.start_date} 至 {trip.end_date}" if trip.start_date and trip.end_date else "日期待确认"
    overview_rows = [row("出行日期", span)]
    if trip.travelers:
        overview_rows.append(row("同行人员", "、".join(trip.travelers)))
    for city, info in list((trip.weather_brief or {}).items())[:3]:
        tone = "attention" if info.get("is_adverse") else "positive"
        overview_rows.append(row(f"{city}天气", f"{info.get('weather', '多云')} {info.get('temperature_c', '')}°C", tone))
    cards = [card("trip_overview", "差旅总览", trip.title, route, overview_rows, tone="positive")]

    leg_rows = []
    has_leg_alert = False
    for leg in trip.legs:
        svc = f"{leg.service_no} " if leg.service_no else ""
        overnight = " [跨夜]" if leg.crosses_midnight else ""
        arr = f" → {_fmt_dt(leg.arrive_at)}" if leg.arrive_at else ""
        tone = "attention" if leg.status in {"delayed", "cancelled"} else ("positive" if leg.status == "booked" else "neutral")
        if leg.status in {"delayed", "cancelled"}:
            has_leg_alert = True
        leg_rows.append(row(
            f"{_leg_direction_label(leg.direction)} · {svc}{leg.origin_city}→{leg.destination_city}".strip(),
            f"{_leg_mode_label(leg.mode)} · {_fmt_dt(leg.depart_at)}{arr}{overnight} · {_leg_status_label(leg.status)}",
            tone,
        ))
    cards.append(card("legs", "交通班次", f"{len(trip.legs)} 段交通" if trip.legs else "待补充交通",
                      rows=leg_rows, tone="attention" if has_leg_alert else "positive"))

    stay_act_rows = []
    for stay in trip.stays:
        late = " · 晚到入住" if stay.late_check_in else ""
        stay_act_rows.append(row(f"住宿 · {stay.city}", f"{stay.name}{late}",
                                 "positive" if stay.status == "booked" else "neutral"))
    for act in trip.activities:
        tag = " [户外]" if act.is_outdoor else ""
        tone = "attention" if act.status == "disrupted" else "neutral"
        stay_act_rows.append(row(f"安排 · {act.title}", f"{_fmt_dt(act.start_at)}{tag}", tone))
    cards.append(card("stays_activities", "住宿与餐玩",
                      f"{len(trip.stays)} 处住宿 · {len(trip.activities)} 项安排", rows=stay_act_rows))

    if trip.disruptions:
        dis_rows = [row(d.summary[:40], f"{d.plan_b_title}", "attention") for d in trip.disruptions]
        cards.append(card("disruptions", "异常预警与 Plan B", f"{len(trip.disruptions)} 项异常预警",
                          "建议核对后一键切换备选方案", rows=dis_rows, tone="attention"))

    done = sum(1 for item in trip.checklist if item.checked)
    chk_rows = [row(item.label, "已完成" if item.checked else "待准备", "positive" if item.checked else "neutral")
                for item in trip.checklist]
    cards.append(card("checklist", "行前准备清单", f"{done} / {len(trip.checklist)} 已完成" if trip.checklist else "暂无清单",
                      rows=chk_rows))
    return cards


def cards_for(state, fallback=()):
    if state.get("trip"):
        return travel_cards(state["trip"], state.get("mcp_enrichment"))
    if state.get("plan"):
        return party_cards(state["plan"], state.get("scheduled_at"), state.get("restaurant"))
    items = state.get("items")
    if isinstance(items, dict):
        return [card("slot:" + key, "日程", data["title"],
                     rows=[row("时间", data["at"]), row("进度", "已完成" if data.get("status") == "completed" else "待完成")])
                for key, data in items.items()] or [card("empty", "日程", "暂无日程条目")]
    fields = (state.get("card") or {}).get("fields") or fallback
    return [card(field["id"], field["label"], str(field["value"])) for field in fields]


def read_plan(store, wid):
    work = store.work(wid)
    version = work["memory_version"]
    confirmed = cards_for(work["state"])
    if version and not confirmed:
        confirmed = [card("record", "当前方案", work["title"], "事项状态已保存")]
    result = {"work_id": wid, "title": work["title"], "subagent_id": work["subagent_id"],
              "version": version, "confirmed": confirmed, "candidate": None}
    row = store.db.execute("""SELECT id FROM tasks
        WHERE owner=? AND work_id=? AND status='waiting_input' AND memory_proposal IS NOT NULL
        AND memory_base=? ORDER BY updated_at DESC, id DESC LIMIT 1""", (store.owner, wid, version)).fetchone()
    if row:
        task = store.task(row["id"])
        output = task["card"] or {}
        result["candidate"] = {"task_id": task["id"], "revision": task["revision"],
                               "card_version": task["card_version"], "summary": output.get("summary", ""),
                               "cards": cards_for(task["memory_proposal"], output.get("fields", ()))}
    return result


def submit_opinion(store, wid, opinion):
    body = opinion.model_dump(mode="json")
    scope = f"plan.opinion:{wid}"
    previous = store.replay(scope, body)
    if previous:
        return store.task(previous), True
    plan = read_plan(store, wid)
    if plan["version"] != opinion.version:
        raise DomainError("方案已更新，请刷新后重新提交意见")
    candidate = plan["candidate"]
    if opinion.mode == "candidate":
        if not candidate or any(candidate[key] != body[key] for key in ("task_id", "revision", "card_version")):
            raise DomainError("这张待确认卡片已更新，请重新打开")
        source_task = candidate["task_id"]
        cards = candidate["cards"]
    else:
        owner_version = store.db.execute("SELECT task_id FROM memories WHERE work_id=? AND version=?",
                                         (wid, opinion.version)).fetchone()
        if not owner_version:
            raise DomainError("还没有已确认的方案可供修改")
        source_task = owner_version["task_id"]
        cards = plan["confirmed"]
    selected = next((item for item in cards if item["id"] == opinion.card_id), None)
    if selected is None:
        raise DomainError("此卡片已变化，请重新打开", 409)
    message = f"我对「{selected['title']}」的意见：{opinion.text}\n请保留其他安排，按我的意见重新整理，待我确认。"
    source = store.task(source_task)
    if not store.sources_live(source):
        raise DomainError("原材料已删除，请添加新的线索后继续", 409)
    if opinion.mode == "candidate":
        action = ActionInput(event_id=opinion.event_id, expected_revision=opinion.revision,
                             card_version=opinion.card_version, kind="revise", message=message)
        result, replayed = store.action(source_task, action.model_dump(mode="json"))
    else:
        task = TaskInput(event_id=opinion.event_id, work_id=wid, screen_ids=source["screen_ids"],
                         instruction=message, interaction_protocol="cloud-v1")
        result, replayed = store.create_task(task.model_dump(mode="json"))
    store.receipt(scope, body, result["id"])
    return result, replayed
