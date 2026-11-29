"""Schedule changes are patches with source times, never an unguarded state replacement."""
from copy import deepcopy
from datetime import datetime
import json
from typing import Annotated, Literal
from unicodedata import normalize

from pydantic import AwareDatetime, Field, StringConstraints, model_validator
from ..models import StrictModel, Identifier
from ..restaurant_search import TravelVenueRequest, venue_requirements
from ..schedule_note import DATE_QUESTION, REVIEW_SUMMARY, answer_change, apply_missing_date, schedule_field
from .base import Proposal, ToolError, tool_call


DetailText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class ScheduleDetails(StrictModel):
    kind: Literal["departure", "arrival", "meeting", "visit", "task", "dining", "lodging"] | None = None
    place: DetailText | None = None
    origin: DetailText | None = None
    destination: DetailText | None = None
    service: DetailText | None = None
    preparations: list[DetailText] | None = Field(default=None, max_length=4)
    notes: list[DetailText] | None = Field(default=None, max_length=3)
    recommendation: TravelVenueRequest | None = None


class ScheduleChange(StrictModel):
    id: Identifier
    title: str | None = Field(default=None, min_length=1, max_length=100)
    at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    details: ScheduleDetails | None = None
    status: Literal["pending", "completed"] | None = None
    before: list[Identifier] | None = Field(default=None, max_length=20)
    source_refs: list[str] = Field(min_length=1, max_length=20)


class ScheduleDraft(StrictModel):
    changes: list[ScheduleChange] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({c.id for c in self.changes}) != len(self.changes):
            raise ValueError("Duplicate schedule item")
        return self


def source_times(context):
    result = {}
    # Only current evidence and authenticated followups may change the current plan.
    for screen in context.task["memory_context"]["screens"]:
        for block in screen["blocks"]:
            # Capture time is NOT notification time; unknown message times stay unknown.
            result[block["source_ref"]] = block.get("message_at")
    for i in context.task["memory_context"]["authenticated_user_inputs"]:
        result[i["source_ref"]] = context.task["updated_at"]
    return result


def cited_text(context, refs):
    bundle = context.task["memory_context"]
    texts = [block["text"] for screen in bundle["screens"] for block in screen["blocks"] if block["source_ref"] in refs]
    texts.extend(item["message"] for item in bundle["authenticated_user_inputs"] if item["source_ref"] in refs)
    return [searchable(text) for text in texts]


def searchable(text):
    return "".join(normalize("NFKC", text).casefold().split())


def schedule_detail_value(item, before):
    value = schedule_field(item["at"], item["status"], before)
    details = item.get("details", {})
    extras = [
        "结束 " + item["ends_at"] if item.get("ends_at") else "",
        " → ".join(filter(None, (details.get("origin"), details.get("destination")))),
        details.get("place", ""), details.get("service", ""),
        *details.get("preparations", []), *details.get("notes", []),
    ]
    if details.get("recommendation"):
        query = TravelVenueRequest.model_validate(details["recommendation"])
        extras.extend(venue_requirements(query))
    return "\n".join([value, *filter(None, extras)])[:1000]


class ScheduleAgent:
    id = "schedule"
    name = "日程安排"
    description = "维护明确时间、截止条件、依赖与用户完成反馈；变更需确认"
    keywords = ("schedule", "日程", "答辩", "截止")
    requires_work = True
    auxiliary_tools = ("time_check", "evidence_review")
    output_tool = "present_schedule"
    output_schema = ScheduleDraft.model_json_schema()
    system_prompt = """你是日程 SubAgent。read_screens 后通过 present_schedule 提交变化项。
保留 state.items 的稳定 id，只提交明确变化。at 必须是带时区的绝对时间；时间模糊就 ask_clarification。
ends_at 仅在资料明确提供结束时刻或时长时填写，必须晚于 at。
details 按事项填写。place、origin、destination、service 使用引用原话中的地点或班次。两端都确定时才填完整路线。
preparations 和 notes 分别保留明确的准备事项与提醒，使用所引用原话中的短句。不要假设发言人就是出发人、接站人或负责人。
需要推荐餐厅或住宿时，生成单独的用餐或入住日程，并填 details.recommendation。kind 选 restaurant 或 hotel，city 和 near 使用已知城市和明确地标。只在用户明确提到时填写步行、预算、清淡和晚到要求。推荐由云端查询，不编写门店名、房价或房态。
改期时只提交变更字段，保留原位置、路线和准备事项。明确撤销某项详情时，可在 details 将该字段设为 null。
before 表示该项必须早于哪些项，仅在原文明确依赖时设置；不能猜测提交必须在答辩前。
未知字段不填。完成状态只能依据 authenticated_user_inputs 的明确完成反馈，不因时间已过自动完成。
source_refs 只能用当前屏幕块或本任务用户补充。历史材料仅用来理解上下文，不据此覆盖当前安排。
必要时可 delegate_time_check 检查有明确授权来源的时间区间。不得写入正式状态或执行日历动作。"""

    def propose(self, arguments, context):
        draft = ScheduleDraft.model_validate(arguments)
        state = deepcopy((context.memory or {}).get("state") or {"items": {}})
        items = state.setdefault("items", {})
        times = source_times(context)
        all_refs, ignored = set(), []
        def question(text, refs):
            return Proposal(question={"question": text, "source_refs": sorted(refs)[:20]})
        for change in draft.changes:
            refs = set(change.source_refs)
            if not refs.issubset(times):
                raise ToolError("日程变更必须引用本轮屏幕或本任务用户补充，不能仅用旧记忆")
            all_refs.update(refs)
            old = items.get(change.id)
            if "at" in change.model_fields_set and change.at is None:
                title = change.title or (old or {}).get("title")
                if title:
                    return question(f"“{title}”定在什么时候？请回复日程名称、完整日期、时间和时区。", refs)
                return question("时间仍不明确，请提供带日期和时区的具体时间。", refs)
            stamp = max((times[r] for r in refs if times[r]), key=datetime.fromisoformat, default=None)
            stamp_dt = datetime.fromisoformat(stamp) if stamp else None
            user_override = any(r.startswith("input:") for r in refs)
            if old and stamp_dt and old.get("source_time") and not user_override:
                if stamp_dt < datetime.fromisoformat(old["source_time"]):
                    ignored.append(change.id)
                    continue
            updated = deepcopy(old or {"id": change.id, "title": change.title or "待确认", "at": None,
                                       "status": "pending", "before": [], "source_time": None})
            for field in ("title", "at", "status", "before"):
                value = getattr(change, field)
                if value is not None:
                    updated[field] = value.isoformat() if field == "at" else value
            if "ends_at" in change.model_fields_set:
                if change.ends_at is None:
                    updated.pop("ends_at", None)
                else:
                    updated["ends_at"] = change.ends_at.isoformat()
            if change.details is not None:
                details = updated.get("details", {})
                support = cited_text(context, refs)
                for name, value in change.details.model_dump(exclude_unset=True).items():
                    if value is None or value == []:
                        details.pop(name, None)
                        continue
                    if name != "kind" and value != details.get(name):
                        if name == "recommendation":
                            values = [value["city"].removesuffix("市"), value["near"]]
                        else:
                            values = [value] if isinstance(value, str) else value
                        if any(not any(searchable(part) in text for text in support) for part in values):
                            raise ToolError("地点、班次、准备事项与备注请使用引用原话中的短句，未知字段请省略")
                    details[name] = value
                if details:
                    updated["details"] = details
                else:
                    updated.pop("details", None)
            if not updated["at"] or updated["title"] == "待确认":
                return question("请补充该日程的标题和带日期、时区的具体时间。", refs)
            ending = datetime.fromisoformat(updated["ends_at"]) if updated.get("ends_at") else None
            if ending is not None and ending <= datetime.fromisoformat(updated["at"]):
                return question(f"“{updated['title']}”的结束时间需要晚于开始时间，请确认新的结束时间。", refs)
            previous_ending = datetime.fromisoformat(old["ends_at"]) if old and old.get("ends_at") else None
            changed = old and (any(updated.get(k) != old.get(k) for k in ("title", "status", "before", "details"))
                               or ending != previous_ending
                               or datetime.fromisoformat(updated["at"]) != datetime.fromisoformat(old["at"]))
            if changed and not stamp:
                return question("这条通知没有可靠的消息时间，是否确认以它修改当前日程？请补充明确的新安排。", refs)
            if changed and not user_override and old.get("source_time") and stamp_dt == datetime.fromisoformat(old["source_time"]):
                return question("同一时间的通知内容存在冲突，请确认应采用的安排。", refs)
            if change.status == "completed" and not any(r.startswith("input:") for r in refs):
                return question("请由用户明确反馈这项工作是否已经完成。", refs)
            if not old or changed:
                updated["source_time"] = stamp
                updated["source_refs"] = sorted(refs)
                items[change.id] = updated
        if len(items) > 20:
            raise ToolError("第一版日程最多20项")
        for item in items.values():
            for following in item["before"]:
                if following not in items:
                    return question("日程依赖指向缺少的事项，请补充相应安排。", all_refs)
                next_start = datetime.fromisoformat(items[following]["at"])
                end = datetime.fromisoformat(item["ends_at"]) if item.get("ends_at") else None
                if datetime.fromisoformat(item["at"]) >= next_start or (end and end > next_start):
                    return question(f"{item['title']}须早于{items[following]['title']}，但当前时间冲突，请确认新的时间。", all_refs)
        previous = (context.memory or {}).get("state") or {"items": {}}
        fields = []
        for key, item in items.items():
            refs = set(item.get("source_refs", [])) & context.source_refs
            if key in previous.get("items", {}):
                # Unchanged fields are supported by the confirmed snapshot, not a new notice.
                if item == previous["items"][key]:
                    refs = set()
                refs.add(context.memory["source_ref"])
            before = "、".join(items[i]["title"] for i in item["before"])
            fields.append({"id": key, "label": item["title"], "value": schedule_detail_value(item, before),
                           "source_refs": sorted(refs)[:20], "editable": False})
        if not fields:
            return question("请提供至少一项明确日程。", all_refs)
        card = {"title": "日程安排", "summary": ("已保留较新的通知。" if ignored else "") +
                ("当前安排没有变化" if state == previous else REVIEW_SUMMARY), "fields": fields}
        return Proposal(card, state if state != previous else None)

    @staticmethod
    def calendar_item(state, item_id):
        return state.get("items", {}).get(item_id)

    def mock_reply(self, messages):
        # Structured fixtures and explicit dated answers use the same proposal and confirmation path.
        evidence = next((json.loads(m["content"]) for m in messages if m.get("name") == "read_screens"), None)
        if evidence is None:
            return tool_call("read_screens", {})
        changes = {}
        for screen in evidence["screens"]:
            for block in screen["blocks"]:
                try:
                    payload = json.loads(block["text"])
                except ValueError:
                    continue
                for c in payload.get("schedule_changes", []) if isinstance(payload, dict) else []:
                    changes[c["id"]] = {**changes.get(c["id"], {}), **c, "source_refs": [block["source_ref"]]}
        state = (evidence.get("memory") or {}).get("state") or {}
        items = state.get("items", {})
        for i in evidence["authenticated_user_inputs"]:
            try:
                payload = json.loads(i["message"])
            except ValueError:
                if changes:
                    apply_missing_date(changes, items, i)
                continue
            for c in payload.get("schedule_changes", []) if isinstance(payload, dict) else []:
                changes[c["id"]] = {**changes.get(c["id"], {}), **c, "source_refs": [i["source_ref"]]}
        if not changes:
            answers = evidence["authenticated_user_inputs"]
            ref = answers[-1]["source_ref"] if answers else evidence["screens"][0]["blocks"][0]["source_ref"]
            if answers:
                change = answer_change(answers[-1], items)
                if change:
                    return tool_call(self.output_tool, {"changes": [change]})
            return tool_call("ask_clarification", {"question": DATE_QUESTION, "source_refs": [ref]})
        return tool_call(self.output_tool, {"changes": list(changes.values())})
