# ScreenMind 0.4.23 专项验收

2026-11-29 在 Android 15 模拟器运行正式内测包，版本代码为 27。聊天材料均为合成样本。聚餐、旅行使用独立测试网关和真实云端模型，聚餐另外调用真实高德 Web 服务。

启动 AuraFlow 后打开 [专项验收](http://127.0.0.1:8766/acceptance)。页面列出三个场景的逐步截图，并提供「运行接口回归」。接口回归使用临时数据库、固定的模型输出和高德响应，覆盖移动网关、候选确认及首页下发。复测本机权限或真实 OCR 时，请使用下列操作和原图。

## 一次性定位

| 步骤 | 验收项 | 截图 |
| --- | --- | --- |
| 1 | 在线索页点「记录位置」，系统请求大致位置权限 | [权限请求](../scripts/home_simulator/qa/location/01-permission.png) |
| 2 | 拒绝授权，App 提示可以手动记录 | [拒绝授权](../scripts/home_simulator/qa/location/02-denied.png) |
| 3 | 网络定位来源不可用，GPS 可用。再次授权后，获取模拟器注入的当前位置 | [获得位置](../scripts/home_simulator/qa/location/03-gps.png) |
| 4 | 点「确认并保存」，线索标为仅本机 | [保存线索](../scripts/home_simulator/qa/location/04-local-save.png) |
| 5 | 关闭系统定位后重新获取，收到开启系统定位的提示 | [定位关闭](../scripts/home_simulator/qa/location/05-system-off.png) |
| 6 | 恢复系统定位，从「我的 → 设备与授权」再次获取位置 | [设备入口](../scripts/home_simulator/qa/location/06-device-entry.png) |

设备入口通过模拟器注入的位置完成验收。线索入口用 `emu geo fix` 初测时曾收到偏离目标区的坐标，也出现过超时。改用 Android 的 GPS 测试提供方注入北京坐标后，核对页显示约 39.874°N、116.472°E 和新的采样时间，保存后文字与坐标一致。

在专用模拟器重跑时，将 `$serial` 换为当前设备编号。读取并记下原授权状态，注入后在 App 点「记录位置」。确认位置后移除测试提供方，并用 `adb shell appops set` 恢复原授权状态。

```powershell
$serial = "emulator-5554"
adb -s $serial shell appops get com.android.shell android:mock_location
adb -s $serial shell appops set com.android.shell android:mock_location allow
adb -s $serial shell cmd location providers add-test-provider gps --requiresSatellite
adb -s $serial shell cmd location providers set-test-provider-enabled gps true
adb -s $serial shell cmd location providers set-test-provider-location gps --location 39.875,116.466 --accuracy 8
# App 核对坐标后执行
adb -s $serial shell cmd location providers remove-test-provider gps
```

接口回归另外检查已同步的位置线索可被读取，首页日程保持原样。

## 高德聚餐

使用此前验收的同一张 [微信聊天原图](../scripts/home_simulator/qa/party/01-original.png)，SHA‑256 为 `522120481c317915d2e99d28e2801b92b5aecba7900aeade4b2181afff6bf337`。聊天里两人约定步行最多 10 分钟、人均最多 80 元，有人不吃辣，城市、店和时间还需要一起选。

| 步骤 | 实测结果 | 截图 |
| --- | --- | --- |
| 1 | 从分享入口接收原图，在本机 OCR 并核对两位发言人 | [接收原图](../scripts/home_simulator/qa/party/02-import.png) · [识别](../scripts/home_simulator/qa/party/03-ocr.png) · [发言人](../scripts/home_simulator/qa/party/04-speakers.png) |
| 2 | 允许上传核对后的文字、保存并同步线索 | [授权](../scripts/home_simulator/qa/party/05-consent.png) · [同步](../scripts/home_simulator/qa/party/06-clue-synced.png) |
| 3 | App 创建周末聚餐并选中该线索。自动化未成功填入首条任务说明，随后通过测试网关提交同一条线索和指令 | [创建事项](../scripts/home_simulator/qa/party/07-create.png) · [选择线索](../scripts/home_simulator/qa/party/08-select-source.png) |
| 4 | 模型追问城市。在 App 补充北京、首都图书馆，以及聊天里的步行、预算和口味限制 | [城市追问](../scripts/home_simulator/qa/party/09-ask-city.png) · [补充条件](../scripts/home_simulator/qa/party/10-answer-city.png) |
| 5 | 实际返回 3 家门店。App 展示步行、人均、推荐理由，以及需要向门店核实的等位和订位信息 | [推荐理由](../scripts/home_simulator/qa/party/11-restaurants.png) · [待核实条件](../scripts/home_simulator/qa/party/12-venue-conditions.png) |
| 6 | 在 App 选择第 2 家山西刀削面（潘家园店）。接着出现共同可用的两个时段，12 月 5 日 19:00 和 12 月 6 日 12:00 | [选择门店](../scripts/home_simulator/qa/party/13-select-venue.png) · [时间备选](../scripts/home_simulator/qa/party/14-time-options.png) |
| 7 | 选择 12 月 5 日 19:00。确认前正式方案版本为 0，草稿为所选餐厅和时间 | [选择时间](../scripts/home_simulator/qa/party/15-select-time.png) · [候选方案](../scripts/home_simulator/qa/party/16-draft.png) · [到店前核对](../scripts/home_simulator/qa/party/17-venue-check.png) |
| 8 | 在 App 确认写入，正式方案升到版本 1。点首页「同步」后，12 月 5 日后续日程显示所选门店和 19:00 | [确认写入](../scripts/home_simulator/qa/party/18-confirm.png) · [首页](../scripts/home_simulator/qa/party/19-home.png) · [详情](../scripts/home_simulator/qa/party/20-detail.png) |

| 当次真实高德结果 | 步行估时 | 参考人均 |
| --- | ---: | ---: |
| 方城长江烩面（华威桥店） | 5 分 23 秒 | 36 元 |
| 山西刀削面（潘家园店） | 5 分 39 秒 | 24 元 |
| 叁叁零鹤岗小串（潘家园店） | 6 分 | 65 元 |

**仍有偏差。** OCR 两次把装饰识别成「二」，并把小桃的「行。」切到阿宁名下。它保留了本次选店及选时间要用的关键条件。正式聚餐入首页后，原始可用时间仍多出一张归到当天的「待确认」卡。 [OCR 核对](../scripts/home_simulator/qa/party/03-ocr.png) · [首页现象](../scripts/home_simulator/qa/party/19-home.png)

## 沪杭苏三日游

两张聊天原图模拟同一会话的先后消息。先发首轮行程截图，选择「日程安排」处理后确认。再发改期截图，在同一云端事项发起第二轮处理，确认后再次同步首页。验收时通过测试网关创建事项及提交两条云端任务，App 内完成截图接收、OCR、核对、同步、确认写入和首页检查。

首轮只要求读取 2026 年 12 月 1 日至 3 日双方已经约好的安排。第二轮聊天把西湖集合从 10:30 改到 11:30，明确原时间作废，博物馆时间不变。平江路还在商量，雷峰塔已经撤回。

| 日期 | 首轮确认 | 第二轮确认 |
| --- | --- | --- |
| 12 月 1 日 | 19:40 上海虹桥出发、20:35 抵达杭州东站 | 两项保留 |
| 12 月 2 日 | 10:30 杭州西湖集合、23:10 杭州东站出发 | 西湖集合改到 11:30、出发时间保留 |
| 12 月 3 日 | 00:50 抵达苏州站、09:30 去苏州博物馆 | 两项保留 |

| 步骤 | 首轮 | 第二轮 |
| --- | --- | --- |
| 聊天原图 | [六项跨城安排](../scripts/home_simulator/qa/travel/a01-original.png) | [改期、未定与取消](../scripts/home_simulator/qa/travel/b01-original.png) |
| App 接收截图 | [收到首轮](../scripts/home_simulator/qa/travel/a02-import.png) | [收到改期](../scripts/home_simulator/qa/travel/b02-import.png) |
| OCR 并核对后允许上传 | [识别文字](../scripts/home_simulator/qa/travel/a03-ocr.png) · [核对授权](../scripts/home_simulator/qa/travel/a04-review.png) | [识别文字](../scripts/home_simulator/qa/travel/b03-ocr.png) · [核对授权](../scripts/home_simulator/qa/travel/b04-review.png) |
| 同步线索 | [首轮线索](../scripts/home_simulator/qa/travel/a05-clue.png) | [改期线索](../scripts/home_simulator/qa/travel/b05-clue.png) |
| 检查候选并确认写入 | [首轮候选](../scripts/home_simulator/qa/travel/a06-draft.png) · [确认后](../scripts/home_simulator/qa/travel/a07-confirmed.png) | [改期候选](../scripts/home_simulator/qa/travel/b06-draft.png) · [确认后](../scripts/home_simulator/qa/travel/b07-confirmed.png) |
| 首页同步 | [首轮同步](../scripts/home_simulator/qa/travel/a08-home.png) | [改期同步](../scripts/home_simulator/qa/travel/b08-home.png) |

真实模型从首轮截图生成六项安排。杭州 23:10 出发和苏州 00:50 抵达分别归入 12 月 2 日和 3 日。第二轮确认前，正式西湖卡仍是 10:30。确认后，原卡更新到 11:30，其余五项沿用原卡标识。平江路和雷峰塔均未写入正式方案。本次覆盖取消未确认的备选，已确认事项的取消和自动预订均未验收。 [12 月 1 日](../scripts/home_simulator/qa/travel/home-1201.png) · [12 月 2 日](../scripts/home_simulator/qa/travel/home-1202.png) · [12 月 3 日](../scripts/home_simulator/qa/travel/home-1203.png) · [凌晨抵达详情](../scripts/home_simulator/qa/travel/suzhou-detail.png)

**首页仍需修复。** 正式六项都按日期分组。首页同时把原始截图的首句当成当天的待确认卡，造成日期错位和重复。该卡与正式行程是两条不同的记录。 [首页错位](../scripts/home_simulator/qa/travel/a08-home.png)
