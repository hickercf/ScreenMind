"""Authenticated mobile API -> real shared Agent runtime, synthetic input, no model bills."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
from backend import main
from screenmind.agents.base import tool_call
from screenmind.api import create_app as create_agent_app
from screenmind.restaurant_search import AmapRestaurantSearch


class AgentBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'WEIGUANG_DB': self.temp.name + '/mobile.db',
            'WEIGUANG_AGENT_ROOT': self.temp.name + '/agents', 'SCREENMIND_PROVIDER': 'mock',
            'SCREENMIND_MEMORY_MODE': 'basic', 'SCREENMIND_MEMORY_EXTRACTOR': 'raw'})
        self.env.start()
        main.ATTEMPTS.clear()
        self.client = TestClient(main.app).__enter__()
        self.a = self.register('alice')
        self.b = self.register('bob')

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    def register(self, name):
        r = self.client.post('/v1/auth/register', json={'username': name, 'password': 'synthetic-password'})
        self.assertEqual(r.status_code, 201)
        return r.json()

    def req(self, method, path, body=None, user=None):
        return self.client.request(method, '/v1/' + path, json=body,
            headers={'Authorization': 'Bearer ' + (user or self.a)['access_token']})

    def upload(self, text, **fields):
        event = {'event_id': str(uuid4()), 'revision': 1, 'event_type': 'message', 'source_kind': 'screenshot_ocr',
            'captured_at': '2026-11-09T12:00:00+08:00', 'payload': {'text': text}, **fields}
        r = self.req('POST', 'events', event)
        self.assertEqual(r.status_code, 200, r.text)
        return event

    def work(self, plugin='information'):
        r = self.req('POST', 'agent/works', {'event_id': str(uuid4()), 'title': '合成事项', 'subagent_id': plugin})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()['work']

    def start(self, work, events):
        body = {'request_id': str(uuid4()), 'work_id': work['id'], 'instruction': '整理这些线索，缺少事实先澄清，候选确认后才生效',
            'events': [{'event_id': e['event_id'], 'revision': e['revision']} for e in events]}
        r = self.req('POST', 'agent/tasks', body)
        self.assertEqual(r.status_code, 202, r.text)
        return r.json()['task'], body

    def wait(self, tid):
        until = time.monotonic() + 10
        while time.monotonic() < until:
            r = self.req('GET', 'agent/tasks/' + tid)
            self.assertEqual(r.status_code, 200, r.text)
            task = r.json()['task']
            if task['status'] not in ('queued', 'running'):
                return task
            time.sleep(.05)
        self.fail('Task did not settle')

    def response(self, task, kind, **fields):
        return {'event_id': str(uuid4()), 'expected_revision': task['revision'],
            'output_version': task['interaction']['output_version'], 'kind': kind, **fields}

    def schedule(self):
        work = self.work('schedule')
        event = self.upload(json.dumps({'schedule_changes': [{'id': 'meeting', 'title': '组会', 'at': '2026-12-10T18:00:00+08:00'}]}))
        task, _ = self.start(work, [event])
        return work, event, self.wait(task['id'])

    def test_amap_restaurant_choice_through_mobile_gateway(self):
        class Provider:
            mode = "openai-compatible"

            async def complete(self, messages, tools):
                evidence = next((json.loads(m["content"]) for m in messages if m["role"] == "tool"), None)
                if evidence is None:
                    return tool_call("read_screens", {})
                if not evidence["authenticated_user_inputs"]:
                    return tool_call("search_amap_restaurants", {"city": "北京", "keyword": "面馆"})
                return tool_call("present_party", {
                    "state": {"title": "聚餐", "time": "2026年12月5日 19:00", "location": "待确认",
                              "participants": [{"id": "a", "name": "小桃"}]},
                    "source_refs": [evidence["screens"][0]["blocks"][0]["source_ref"]],
                })

            async def close(self):
                pass

        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "1", "pois": [
            {"id": "m1", "name": "清汤面馆", "type": "餐饮服务;中餐厅;面馆", "typecode": "050100", "address": "望京路 10 号"},
            {"id": "m2", "name": "手工面馆", "type": "餐饮服务;中餐厅;面馆", "typecode": "050100", "address": "望京路 12 号"},
        ]}))
        search = AmapRestaurantSearch("test-key", transport=transport)
        hub = self.client.app.state.agent_hub
        with (patch.object(hub, "settings", replace(hub.settings, amap_web_key="test-key")),
              patch("backend.agent_bridge.create_app", side_effect=lambda cfg: create_agent_app(cfg, provider=Provider())),
              patch("screenmind.worker.AmapRestaurantSearch", return_value=search)):
            work = self.work("party")
            event = self.upload("12月5日18:30以后有空，6日12:00也行。\n我在北京。")
            submitted, _ = self.start(work, [event])
            task = self.wait(submitted["id"])
            output = task["interaction"]
            route = f"agent/tasks/{task['id']}"
            self.assertEqual(output["kind"], "clarification")
            self.assertEqual(len(output["restaurant_choices"]), 2)
            self.assertEqual(self.req("GET", route, user=self.b).status_code, 404)
            home = self.req("GET", "home/sdui").json()
            self.assertFalse(any(event.get("sourceTaskId") == task["id"] for event in home["events"]))
            self.assertIn("evt_" + event["event_id"], {item["id"] for item in home["events"]})

            reply = self.response(task, "answer", question_id=output["question_id"], answer="2")
            response = self.req("POST", route + "/responses", reply)
            self.assertEqual(response.status_code, 202, response.text)
            selected = self.wait(task["id"])
            self.assertEqual(selected["memory_proposal"]["plan"]["location"], "手工面馆")
            accept = self.response(selected, "accept_state", proposal_id=selected["interaction"]["proposal_id"])
            response = self.req("POST", route + "/responses", accept)
            self.assertEqual(response.status_code, 202, response.text)
            deck = self.req("GET", f"agent/works/{work['id']}/plan").json()
            self.assertEqual(deck["version"], 1)
            self.assertEqual(deck["confirmed"][0]["value"], "手工面馆")
            home = self.req("GET", "home/sdui").json()
            self.assertNotIn("evt_" + event["event_id"], {item["id"] for item in home["events"]})
            self.assertIn(event["event_id"], {item["event_id"] for item in self.req("GET", "events").json()["items"]})

    def test_memory_and_delegation_endpoints_preserve_account_isolation(self):
        w = self.work()
        path = f"agent/works/{w['id']}"
        self.assertEqual(self.req('GET', path+'/memory-index').status_code, 200)
        self.assertEqual(self.req('GET', path+'/memories').json()['enabled'], False)
        self.assertEqual(self.req('GET', path+'/memories', user=self.b).status_code, 404)
        self.assertEqual(self.req('POST', path+'/memory-index/rebuild', {}, user=self.b).status_code, 404)
        event = self.upload('合成记忆隔离测试')
        task, _ = self.start(w, [event])
        self.wait(task['id'])
        self.assertEqual(self.req('GET', f"agent/tasks/{task['id']}/delegations").status_code, 200)
        self.assertEqual(self.req('GET', f"agent/tasks/{task['id']}/delegations", user=self.b).status_code, 404)

    def test_plan_is_account_scoped_and_hides_superseded_candidates(self):
        work, _, first = self.schedule()
        url = f"agent/works/{work['id']}/plan"
        self.assertEqual(self.req("GET", url, user=self.b).status_code, 404)
        self.assertEqual(self.client.get("/v1/" + url).status_code, 401)
        result = self.req("GET", url)
        self.assertEqual(result.headers["cache-control"], "no-store")
        plan = result.json()
        self.assertEqual(plan["version"], 0)
        self.assertEqual(plan["confirmed"], [])
        self.assertEqual(plan["candidate"]["task_id"], first["id"])
        self.assertEqual(plan["candidate"]["cards"][0]["value"], "组会")
        second, _ = self.start(work, [self.upload(json.dumps({
            'schedule_changes': [{'id':'other', 'title':'讨论', 'at':'2026-12-10T19:00:00+08:00'}]
        }))])
        second = self.wait(second["id"])
        self.assertEqual(self.req("GET", url).json()["candidate"]["task_id"], second["id"])
        body = self.response(first, "accept_state", proposal_id=first["interaction"]["proposal_id"])
        self.assertEqual(self.req("POST", f"agent/tasks/{first['id']}/responses", body).status_code, 202)
        plan = self.req("GET", url).json()
        self.assertEqual(plan["version"], 1)
        self.assertIsNone(plan["candidate"])
        self.assertEqual(plan["confirmed"][0]["value"], "组会")

    def test_party_weekday_stays_on_the_confirmed_date_in_home_and_detail(self):
        work = self.work('party')
        captured = '2026-11-30T12:30:00+08:00'
        messages = ['聚会名称：合成事项（标题待确认）', '参加成员：小林、小王', '时间：周六 18:30', '地点：湖畔餐厅']
        event = self.upload('\n'.join(messages), captured_at=captured, payload={
            'text': '\n'.join(messages),
            'screen': {'event_id': 'party-weekday', 'session_id': 'party-weekday', 'app_package': 'com.example.party',
                       'app_name': '合成聊天', 'page_title': '聚会', 'captured_at': captured,
                       'blocks': [{'id': str(i), 'kind': 'chat', 'text': text, 'message_at': '2026-11-26T16:30:00+08:00'}
                                  for i, text in enumerate(messages)]},
        })
        task, _ = self.start(work, [event])
        task = self.wait(task['id'])
        self.assertEqual(task['memory_proposal']['scheduled_at'], '2026-11-28T18:30:00+08:00')
        self.assertEqual(self.req('GET', f"agent/works/{work['id']}").json()['work']['state'], {})
        reply = self.response(task, 'accept_state', proposal_id=task['interaction']['proposal_id'])
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", reply).status_code, 202)
        headers = {'Authorization': 'Bearer ' + self.a['access_token']}
        eid = f"work_{work['id']}_party"
        def home(day):
            response = self.client.get('/api/v1/home/timeline', headers=headers,
                                       params={'date': day, 'clientCapabilities': 'ANDROID_COMPAT'})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()
        def cards(day):
            snapshot = home(day)
            return [c for c in [snapshot['nowFocusCard'], *snapshot['timelineEvents']] if c]

        self.assertNotIn(eid, {c['eventId'] for c in cards('2026-11-26')})
        saturday = home('2026-11-28')
        card = next(c for c in [saturday['nowFocusCard'], *saturday['timelineEvents']] if c and c['eventId'] == eid)
        self.assertEqual(card['timing']['startAt'], '2026-11-28T18:30:00+08:00')
        self.assertIsNone(card['timing']['endAt'])
        native = next(c for c in saturday['nativeState']['events'] if c['id'] == eid)
        self.assertEqual(native['timing'], card['timing'])
        self.assertIn(work['title'], native['title'])
        self.assertNotIn('标题待确认', native['title'])
        clue_id = f"evt_{event['event_id']}"
        self.assertNotIn(clue_id, {c['id'] for c in saturday['nativeState']['events']})
        self.assertNotIn(clue_id, {c['eventId'] for c in cards('2026-11-30')})
        self.assertIn(event['event_id'], {row['event_id'] for row in self.req('GET', 'events').json()['items']})
        detail = self.client.get(f'/api/v1/events/{eid}/detail', headers=headers).json()
        self.assertEqual(detail['timing'], card['timing'])
        plan = self.req('GET', f"agent/works/{work['id']}/plan").json()
        self.assertEqual(plan['confirmed'][0]['rows'][0]['value'], '2026年11月28日 18:30')

    def structured_event(self):
        text = '周五在A302讨论，记得带电脑'
        screen = {'event_id': 'evt-capture', 'session_id': 'sess-capture', 'app_package': 'com.tencent.mm',
            'app_name': '微信', 'page_title': '项目组', 'captured_at': '2026-11-13T12:00:00+08:00',
            'blocks': [{'id': 'bubble-1', 'kind': 'chat', 'speaker': '小林', 'text': text,
                        'message_at': '2026-11-13T11:58:00+08:00', 'bbox': [10, 20, 800, 70]}]}
        return {'event_id': str(uuid4()), 'revision': 1, 'event_type': 'message', 'source_kind': 'screenshot_ocr',
                'captured_at': screen['captured_at'], 'payload': {'text': text, 'screen': screen}}

    def test_structured_capture_preserves_messages_confirmation_and_isolation(self):
        event = self.structured_event()
        self.assertEqual(self.req('POST', 'events', event).status_code, 200)
        self.assertEqual(self.req('POST', 'events', event).status_code, 200)
        work = self.work()
        task, request = self.start(work, [event])
        self.assertEqual(self.req('POST', 'agent/tasks', request).json()['task']['id'], task['id'])
        settled = self.wait(task['id'])
        screen = settled['memory_context']['screens'][0]
        self.assertEqual(screen['app_package'], 'com.tencent.mm')
        self.assertEqual(screen['page_title'], '项目组')
        self.assertEqual(screen['blocks'][0]['speaker'], '小林')
        self.assertEqual(screen['blocks'][0]['bbox'], [10,20,800,70])
        self.assertIn('11:58:00', screen['blocks'][0]['message_at'])
        self.assertEqual(self.req('GET', 'agent/works/'+work['id']).json()['work']['memory_version'], 0)
        self.assertEqual(self.req('POST', 'agent/tasks', request, user=self.b).status_code, 404)
        output = settled['interaction']
        response = self.response(settled, 'accept_state', proposal_id=output['proposal_id'])
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", response).status_code, 202)
        self.assertEqual(self.req('GET', 'agent/works/'+work['id']).json()['work']['memory_version'], 1)

    def test_structured_capture_rejects_drift_invalid_coordinates_and_fake_owner(self):
        for mutate in (
            lambda e: e['payload'].update(text='另一个版本的文字'),
            lambda e: e['payload']['screen']['blocks'][0].update(bbox=[0,0,1001,1]),
            lambda e: e['payload']['screen'].update(owner='another-user'),
            lambda e: e.update(source_kind='manual'),
            lambda e: e.update(captured_at='2026-11-12T12:00:00+08:00'),
        ):
            event = self.structured_event(); mutate(event)
            self.assertEqual(self.req('POST', 'events', event).status_code, 422)

    def test_structured_capture_retains_user_occurrence_time_without_replacing_message_time(self):
        event = self.structured_event()
        event['occurred_at'] = '2026-12-10T18:00:00+08:00'
        self.assertEqual(self.req('POST', 'events', event).status_code, 200)
        task,_ = self.start(self.work(),[event])
        blocks = self.wait(task['id'])['memory_context']['screens'][0]['blocks']
        self.assertIn('11:58:00', blocks[0]['message_at'])
        self.assertTrue(any('2026-12-10T18:00:00+08:00' in b['text'] and '不是消息发送时间' in b['text'] for b in blocks))

    def test_async_flow_scope_and_retry_identity(self):
        w = self.work()
        e = self.upload('截图里的材料截止时间：2026年12月10日17:00。')
        task, body = self.start(w, [e])
        replay = self.req('POST', 'agent/tasks', body)
        self.assertEqual(replay.json()['task']['id'], task['id'])
        final = self.wait(task['id'])
        self.assertEqual(final['status'], 'waiting_input')
        self.assertEqual(final['interaction']['kind'], 'state_proposal')
        self.assertEqual(final['mobile_evidence'][0]['event_id'], e['event_id'])
        for path in ('agent/tasks/' + task['id'], 'agent/works/' + w['id']):
            self.assertEqual(self.req('GET', path, user=self.b).status_code, 404)
        self.assertEqual(self.req('GET', 'agent/tasks', user=self.b).json()['tasks'], [])
        self.assertEqual(self.req('POST', 'agent/tasks', body, user=self.b).status_code, 404)
        self.assertEqual(self.client.get('/v1/agent/tasks').status_code, 401)
        self.assertEqual(self.req('POST', 'agent/tasks', {**body, 'owner': self.b['user']['id']}).status_code, 422)

    def test_schedule_state_and_separate_calendar_authorization(self):
        w, event, task = self.schedule()
        self.assertEqual(task['interaction']['kind'], 'state_proposal')
        response = self.response(task, 'accept_state', proposal_id=task['interaction']['proposal_id'])
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", response).status_code, 202)
        body = {'event_id': str(uuid4()), 'expected_state_version': 1, 'item_id': 'meeting', 'end': '2026-12-10T18:30:00+08:00'}
        preview = self.req('POST', f"agent/works/{w['id']}/action-proposals", body)
        self.assertEqual(preview.status_code, 201, preview.text)
        task = preview.json()['task']; aid = task['interaction']['action_id']
        self.assertEqual(self.req('GET', f'agent/actions/{aid}/calendar').status_code, 404)
        auth = self.response(task, 'authorize_action', action_id=aid)
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", auth).status_code, 202)
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", auth).status_code, 202)
        until = time.monotonic() + 5
        while time.monotonic() < until:
            result = self.req('GET', f'agent/actions/{aid}').json()['action']
            if result['status'] == 'succeeded': break
            time.sleep(.05)
        self.assertEqual(result['status'], 'succeeded')
        calendar = self.req('GET', f'agent/actions/{aid}/calendar').json()
        self.assertIn('SUMMARY:组会', calendar['content'])
        self.assertFalse(calendar['calendar_imported'])
        self.assertEqual(self.req('GET', f'agent/actions/{aid}/artifact', user=self.b).status_code, 404)

    def test_revision_update_invalidates_old_candidate_and_rejects_stale_input(self):
        w, event, task = self.schedule()
        event['revision'] = 2
        event['payload']['text'] = '时间有变化，待确认。'
        self.assertEqual(self.req('POST', 'events', event).status_code, 200)
        old = self.req('GET', 'agent/tasks/' + task['id']).json()['task']
        self.assertEqual(old['status'], 'failed')
        retry = {'event_id': str(uuid4()), 'expected_revision': old['revision'], 'kind': 'retry'}
        self.assertEqual(self.req('POST', f"agent/tasks/{old['id']}/actions", retry).status_code, 409)
        self.assertEqual(self.req('GET', 'agent/health').json()['status'], 'ok')
        response = self.response(task, 'accept_state', proposal_id=task['interaction']['proposal_id'])
        self.assertEqual(self.req('POST', f"agent/tasks/{task['id']}/responses", response).status_code, 409)
        body = {'request_id': str(uuid4()), 'work_id': w['id'], 'instruction': '整理', 'events': [{'event_id': event['event_id'], 'revision': 1}]}
        self.assertEqual(self.req('POST', 'agent/tasks', body).status_code, 409)
        self.assertEqual(self.req('GET', 'agent/works/' + w['id']).json()['work']['memory_version'], 0)
        # A health response alone cannot prove that the scheduler survived.
        other = self.work()
        next_task, _ = self.start(other, [event])
        self.assertEqual(self.wait(next_task['id'])['status'], 'waiting_input')

    def test_confirmed_schedule_hides_only_the_consumed_chat_revisions_through_reschedule(self):
        work = self.work("schedule")

        def chat(text, message_at, start_at, **fields):
            changes = [{"id": "west-lake", "at": start_at, **fields}]
            fixture = json.dumps({"schedule_changes": changes}, ensure_ascii=False)
            stamp = "2026-11-29T12:00:00+08:00"
            return self.upload(text, captured_at=stamp, payload={"text": f"{text}\n{fixture}", "screen": {
                "event_id": str(uuid4()), "session_id": "trip", "app_package": "cn.screenmind.qachat",
                "app_name": "合成聊天", "page_title": "旅行", "captured_at": stamp,
                "blocks": [{"id": "chat", "kind": "chat", "message_at": message_at, "text": text},
                           {"id": "fixture", "kind": "chat", "message_at": message_at, "text": fixture}],
            }})

        def home():
            return {card["id"]: card for card in self.req("GET", "home/sdui").json()["events"]}

        def accept(event):
            task, _ = self.start(work, [event])
            task = self.wait(task["id"])
            self.assertIn("evt_" + event["event_id"], home())
            reply = self.response(task, "accept_state", proposal_id=task["interaction"]["proposal_id"])
            self.assertEqual(self.req("POST", f"agent/tasks/{task['id']}/responses", reply).status_code, 202)

        first = chat("12月2日10:30杭州西湖集合。", "2026-11-29T08:26:00+08:00",
                     "2026-12-02T10:30:00+08:00", title="杭州西湖集合")
        second = chat("西湖集合改到12月2日11:30。", "2026-11-29T09:02:00+08:00", "2026-12-02T11:30:00+08:00")
        unrelated = self.upload("12月3日15:00平江路还没定。")
        formal = f"work_{work['id']}_item_west-lake"
        accept(first)
        self.assertEqual(home()[formal]["scheduledAt"], "2026-12-02T10:30:00+08:00")
        accept(second)
        cards = home()
        self.assertEqual(cards[formal]["scheduledAt"], "2026-12-02T11:30:00+08:00")
        self.assertNotIn("evt_" + first["event_id"], cards)
        self.assertNotIn("evt_" + second["event_id"], cards)
        self.assertIn("evt_" + unrelated["event_id"], cards)
        self.assertTrue({first["event_id"], second["event_id"]}.issubset(
            {item["event_id"] for item in self.req("GET", "events").json()["items"]}))
        first["revision"] = 2
        blocks = first["payload"]["screen"]["blocks"]
        blocks[0]["text"] = "12月2日12:00提出另一种安排，等确认。"
        first["payload"]["text"] = "\n".join(block["text"] for block in blocks)
        self.assertEqual(self.req("POST", "events", first).status_code, 200)
        self.assertIn("evt_" + first["event_id"], home())

    def test_schedule_timeline_exposes_grounded_details_and_keeps_them_on_reschedule(self):
        work = self.work("schedule")
        card_id = f"work_{work['id']}_item_train"

        def submit(change, stamp):
            text = json.dumps({"schedule_changes": [{"id": "train", **change}]}, ensure_ascii=False)
            event = self.upload(text, captured_at=stamp, payload={"text": text, "screen": {
                "event_id": str(uuid4()), "session_id": "trip", "app_package": "cn.screenmind.qachat",
                "app_name": "合成聊天", "page_title": "旅行", "captured_at": stamp,
                "blocks": [{"id": "chat", "kind": "chat", "text": text, "message_at": stamp}],
            }})
            task, _ = self.start(work, [event])
            return self.wait(task["id"])

        def accept(task):
            reply = self.response(task, "accept_state", proposal_id=task["interaction"]["proposal_id"])
            self.assertEqual(self.req("POST", f"agent/tasks/{task['id']}/responses", reply).status_code, 202)

        headers = {"Authorization": "Bearer " + self.a["access_token"]}

        def timeline(date):
            response = self.client.get("/api/v1/home/timeline", headers=headers, params={"date": date})
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            return [card for card in [body["nowFocusCard"], *body["timelineEvents"]] if card]

        first = submit({"title": "夜间列车", "at": "2026-12-02T23:10:00+08:00",
                        "ends_at": "2026-12-03T00:50:00+08:00", "details": {
                            "kind": "departure", "origin": "杭州东站", "destination": "苏州站",
                            "service": "G1234", "preparations": ["带身份证"],
                        }}, "2026-11-29T09:00:00+08:00")
        self.assertNotIn(card_id, {card["eventId"] for card in timeline("2026-12-02")})
        accept(first)
        for day in ("2026-12-02", "2026-12-03"):
            card = next(card for card in timeline(day) if card["eventId"] == card_id)
            self.assertEqual(card["category"], "TRAVEL")
            self.assertEqual(card["timing"]["durationMinutes"], 100)
        new = submit({"at": "2026-12-02T23:20:00+08:00"}, "2026-11-29T10:00:00+08:00")
        accept(new)
        detail = self.client.get(f"/api/v1/events/{card_id}/detail", headers=headers).json()
        overview = next(block["data"] for block in detail["detailBlocks"] if block["blockType"] == "SCHEDULE_OVERVIEW")
        self.assertEqual((overview["origin"], overview["destination"], overview["service"]), ("杭州东站", "苏州站", "G1234"))
        self.assertEqual(overview["preparations"], ["带身份证"])
        self.assertEqual(overview["timing"]["startAt"], "2026-12-02T23:20:00+08:00")
        self.assertEqual(overview["timing"]["endAt"], "2026-12-03T00:50:00+08:00")
        self.assertEqual(overview["timing"]["durationMinutes"], 90)

    def test_delete_persists_and_invalidates_after_restart(self):
        w, event, task = self.schedule()
        self.client.__exit__(None, None, None)
        self.client = TestClient(main.app).__enter__()
        self.assertEqual(self.req('DELETE', 'events/' + event['event_id']).status_code, 200)
        # Child engine is still unopened, durable invalidation must survive until its first request.
        old = self.req('GET', 'agent/tasks/' + task['id']).json()['task']
        self.assertEqual(old['status'], 'failed')
        with closing(sqlite3.connect(main.database_path())) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM agent_invalidations').fetchone()[0], 0)

    def test_clarification_answer_resumes_same_task(self):
        w = self.work('schedule')
        e = self.upload(json.dumps({'schedule_changes': [{'id': 'x', 'title': '组会'}]}))
        task, _ = self.start(w, [e]); task = self.wait(task['id'])
        self.assertEqual(task['interaction']['kind'], 'clarification')
        answer = self.response(task, 'answer', question_id=task['interaction']['question_id'],
            answer=json.dumps({'schedule_changes': [{'id': 'x', 'at': '2026-12-10T18:00:00+08:00'}]}))
        r = self.req('POST', f"agent/tasks/{task['id']}/responses", answer)
        self.assertEqual(r.status_code, 202, r.text)
        final = self.wait(task['id'])
        self.assertEqual(final['revision'], 2)
        self.assertEqual(final['interaction']['kind'], 'state_proposal')

    def test_text_chunks_and_occurrence_time_not_message_time(self):
        w = self.work()
        event = self.upload('甲' * 10000, occurred_at='2026-12-10T18:00:00+08:00', source_kind='calendar', event_type='schedule')
        task, _ = self.start(w, [event]); task = self.wait(task['id'])
        screens = task['memory_context']['screens']
        self.assertEqual(len(screens[0]['blocks']), 4)
        self.assertTrue(all(b['message_at'] is None for b in screens[0]['blocks']))
        self.assertEqual(sum(len(b['text']) for b in screens[0]['blocks'] if b['id'].startswith('text_')), 10000)

    def test_lru_eviction_handles_unlimited_users_within_idle_window_and_preserves_state(self):
        hub = self.client.app.state.agent_hub
        hub.max_open = 2
        hub.idle_seconds = 60
        stamp = [1000.0]

        def tick():
            stamp[0] += 0.1
            return stamp[0]

        with patch('backend.agent_bridge.monotonic', side_effect=tick):
            work_a = self.work()
            work_b = self.req('POST', 'agent/works', {'event_id': str(uuid4()), 'title': 'Bob事项', 'subagent_id': 'information'}, user=self.b)
            self.assertEqual(work_b.status_code, 201, work_b.text)
            work_b_id = work_b.json()['work']['id']
            self.assertEqual(len(hub.entries), 2)
            self.assertEqual(hub.metrics()['evicted_count'], 0)

            # Touch Alice so Bob becomes least-recently-used.
            self.assertEqual(self.req('GET', 'agent/works').status_code, 200)

            # Register and access 4 more users well within idle_seconds (60s).
            extra_users = []
            with closing(sqlite3.connect(main.database_path())) as conn, conn:
                password = main.PASSWORDS.hash('synthetic-password')
                for i in range(4):
                    uid, name = str(uuid4()), f'lru_user_{i}'
                    conn.execute('INSERT INTO users VALUES (?,?,?,?)', (uid, name, password, main.now()))
                    extra_users.append(main.issue_session(conn, uid, name))

            # First extra user evicts Bob (LRU) while keeping Alice (MRU) warm.
            first_extra = self.req('GET', 'agent/works', user=extra_users[0])
            self.assertEqual(first_extra.status_code, 200, first_extra.text)
            self.assertIn(self.a['user']['id'], hub.entries)
            self.assertNotIn(self.b['user']['id'], hub.entries)
            self.assertEqual(len(hub.entries), 2)
            self.assertEqual(hub.metrics()['evicted_count'], 1)

            # Remaining users also succeed via LRU without hitting a 503 ceiling.
            for user in extra_users[1:]:
                r = self.req('GET', 'agent/works', user=user)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertLessEqual(len(hub.entries), 2)
            self.assertGreaterEqual(hub.metrics()['evicted_count'], 4)

            # Evicted accounts seamlessly restore private state and preserve isolation.
            restored_b = self.req('GET', 'agent/works', user=self.b)
            self.assertEqual(restored_b.status_code, 200, restored_b.text)
            self.assertEqual([w['id'] for w in restored_b.json()['works']], [work_b_id])
            self.assertEqual(self.req('GET', 'agent/works/' + work_a['id'], user=self.b).status_code, 404)
            restored_a = self.req('GET', 'agent/works')
            self.assertEqual(restored_a.status_code, 200, restored_a.text)
            self.assertEqual([w['id'] for w in restored_a.json()['works']], [work_a['id']])

    def test_lru_never_evicts_active_request_or_running_task(self):
        hub = self.client.app.state.agent_hub
        hub.max_open = 1
        hub.idle_seconds = 0
        work = self.work()
        entered, release = threading.Event(), threading.Event()

        async def hold_lock():
            async with hub.lock(self.a['user']['id']):
                entered.set()
                await asyncio.to_thread(release.wait, 10)

        pending = self.client.portal.start_task_soon(hold_lock)
        try:
            self.assertTrue(entered.wait(5))
            blocked = self.req('GET', 'agent/works', user=self.b)
            self.assertEqual(blocked.status_code, 503)
            self.assertEqual(blocked.headers['Retry-After'], '5')
            self.assertEqual(hub.metrics()['evicted_count'], 0)
        finally:
            release.set()
            pending.result(5)

        # Once the lock is released, LRU cleanly evicts Alice for Bob.
        self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 200)
        self.assertEqual(hub.metrics()['evicted_count'], 1)
        self.assertEqual(self.req('GET', 'agent/works/' + work['id']).status_code, 200)

        # Queued and running tasks also block eviction until settled.
        event = self.upload('周五18:00提交软创材料')
        child = hub.entries[self.a['user']['id']].app
        provider = child.state.runtime.provider
        orig_complete = provider.complete
        task_entered, task_release = threading.Event(), threading.Event()

        async def paused_complete(*args, **kwargs):
            task_entered.set()
            await asyncio.to_thread(task_release.wait, 10)
            return await orig_complete(*args, **kwargs)

        with patch.object(provider, 'complete', paused_complete):
            with patch.object(child.state.store, 'queued', return_value=[]):
                task, _ = self.start(work, [event])
                self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 503)
            try:
                self.assertTrue(task_entered.wait(5))
                self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 503)
            finally:
                task_release.set()
            final = self.wait(task['id'])

        self.assertIn(final['status'], ('completed', 'waiting_input'))
        self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 200)
        self.assertEqual(self.req('GET', 'agent/tasks/' + task['id']).json()['task']['status'], final['status'])

    def test_evicted_workspace_honors_durable_invalidation_on_reload(self):
        hub = self.client.app.state.agent_hub
        hub.max_open = 1
        hub.idle_seconds = 60
        _, event, task = self.schedule()
        self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 200)
        self.assertNotIn(self.a['user']['id'], hub.entries)
        self.assertEqual(self.req('DELETE', 'events/' + event['event_id']).status_code, 200)
        self.assertNotIn(self.a['user']['id'], hub.entries)
        recovered = self.req('GET', 'agent/tasks/' + task['id'])
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()['task']['status'], 'failed')

    def test_sqlite_wal_busy_timeout_synchronous_and_metrics_snapshot(self):
        hub = self.client.app.state.agent_hub
        with closing(hub.connect()) as conn:
            self.assertEqual(str(conn.execute('PRAGMA journal_mode').fetchone()[0]).lower(), 'wal')
            self.assertEqual(conn.execute('PRAGMA busy_timeout').fetchone()[0], 5000)
            self.assertEqual(conn.execute('PRAGMA synchronous').fetchone()[0], 1)

        health_resp = self.req('GET', 'agent/health')
        self.assertEqual(health_resp.status_code, 200, health_resp.text)
        body = health_resp.json()
        self.assertEqual(body['status'], 'ok')
        self.assertIn('hub', body)

        # Child workspace SQLite also applies WAL + busy_timeout=5000 + synchronous=NORMAL.
        child_db = hub.entries[self.a['user']['id']].app.state.store.db
        mode, timeout_ms, sync_mode = self.client.portal.call(lambda: (
            str(child_db.execute('PRAGMA journal_mode').fetchone()[0]).lower(),
            child_db.execute('PRAGMA busy_timeout').fetchone()[0],
            child_db.execute('PRAGMA synchronous').fetchone()[0],
        ))
        self.assertEqual(mode, 'wal')
        self.assertEqual(timeout_ms, 5000)
        self.assertEqual(sync_mode, 1)

        snap = body['hub']
        expected_keys = {
            'active_workspaces', 'max_workspaces', 'busy_workspaces', 'evicted_count',
            'idle_seconds', 'rss_mb', 'provider', 'model', 'base_url_host',
            'amap_enabled', 'wal_enabled', 'sqlite_busy_timeout_ms',
            'sqlite_synchronous', 'uptime_seconds',
        }
        self.assertTrue(expected_keys.issubset(snap.keys()))
        self.assertEqual(snap['active_workspaces'], 1)
        self.assertEqual(snap['max_workspaces'], hub.max_open)
        self.assertEqual(snap['provider'], 'mock')
        self.assertEqual(snap['model'], 'deterministic-demo')
        self.assertTrue(snap['wal_enabled'])
        self.assertEqual(snap['sqlite_busy_timeout_ms'], 5000)
        self.assertEqual(snap['sqlite_synchronous'], 'NORMAL')
        self.assertGreater(snap['rss_mb'], 0)
        for forbidden in ('model_key', 'api_key', 'amap_web_key', 'password'):
            self.assertNotIn(forbidden, snap)

    def test_expired_idle_workspaces_reaped_after_idle_window(self):
        hub = self.client.app.state.agent_hub
        hub.max_open = 2
        hub.idle_seconds = 60
        stamp = [1000.0]

        with patch('backend.agent_bridge.monotonic', side_effect=lambda: stamp[0]):
            self.assertEqual(self.req('GET', 'agent/works').status_code, 200)
            self.assertEqual(self.req('GET', 'agent/works', user=self.b).status_code, 200)
            self.assertEqual(len(hub.entries), 2)

            with closing(sqlite3.connect(main.database_path())) as conn, conn:
                uid, name = str(uuid4()), 'expired_reap_user'
                conn.execute('INSERT INTO users VALUES (?,?,?,?)', (uid, name, main.PASSWORDS.hash('synthetic-password'), main.now()))
                third = main.issue_session(conn, uid, name)

            # Advance beyond idle_seconds so both Alice and Bob expire and get reaped on next open.
            stamp[0] += 120
            self.assertEqual(self.req('GET', 'agent/works', user=third).status_code, 200)
            self.assertEqual(list(hub.entries.keys()), [third['user']['id']])
            self.assertEqual(hub.metrics()['evicted_count'], 2)


if __name__ == '__main__':
    unittest.main()
