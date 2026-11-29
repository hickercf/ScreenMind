# 聊天 OCR 与首页重复卡回归验收

2026-11-29 · Android 15 模拟器 · 0.4.23 修复构建。使用真实云端模型和独立测试网关，聚餐调用真实高德 Web 服务。三张输入图片沿用[上一轮验收](AURAFLOW_ACCEPTANCE_0423.md)的同一批合成聊天截图。

## 聚餐

| 步骤 | 验收项 | 截图 |
| --- | --- | --- |
| 1 | App 接收同一张微信截图 | [原图](../scripts/home_simulator/qa/ocr-home-fix/party/01-original.png) · [接收](../scripts/home_simulator/qa/ocr-home-fix/party/02-import.png) |
| 2 | OCR 读出七条消息。两处头像装饰不再产生「二」。「6日12:00也行。」保持在小桃的首条消息中。预算、步行时限和两位发言人的可用时段均保留 | [OCR](../scripts/home_simulator/qa/ocr-home-fix/party/03-ocr.png) · [发言人](../scripts/home_simulator/qa/ocr-home-fix/party/04-speakers.png) |
| 3 | 授权上传核对后的文字，同步线索，创建聚餐事项并选择原聊天 | [授权](../scripts/home_simulator/qa/ocr-home-fix/party/05-consent.png) · [已同步](../scripts/home_simulator/qa/ocr-home-fix/party/06-clue-synced.png) · [创建事项](../scripts/home_simulator/qa/ocr-home-fix/party/07-create.png) · [选线索](../scripts/home_simulator/qa/ocr-home-fix/party/08-select-source.png) · [提交阶段](../scripts/home_simulator/qa/ocr-home-fix/party/09-submit.png) |
| 4 | 追问城市，在 App 补充北京首都图书馆和原有限制。高德返回符合步行与预算限制的候选，App 显示门店、估时、参考人均及到店前核对事项 | [追问](../scripts/home_simulator/qa/ocr-home-fix/party/10-city-question.png) · [补充条件](../scripts/home_simulator/qa/ocr-home-fix/party/11-city-answer.png) · [门店候选](../scripts/home_simulator/qa/ocr-home-fix/party/12-restaurants.png) · [待核实条件](../scripts/home_simulator/qa/ocr-home-fix/party/13-restrictions.png) |
| 5 | 选择第二家山西刀削面（潘家园店），从 12 月 5 日 19:00 与 12 月 6 日 12:00 中选定前者 | [选店](../scripts/home_simulator/qa/ocr-home-fix/party/14-select-venue.png) · [时间备选](../scripts/home_simulator/qa/ocr-home-fix/party/15-time-options.png) · [选时间](../scripts/home_simulator/qa/ocr-home-fix/party/16-select-time.png) · [核对草稿](../scripts/home_simulator/qa/ocr-home-fix/party/17-review.png) |
| 6 | 确认写入后同步首页。正式卡显示所选门店和日期，首页没有原聊天的待确认卡，线索页仍可查看原聊天 | [确认](../scripts/home_simulator/qa/ocr-home-fix/party/18-confirm.png) · [首页](../scripts/home_simulator/qa/ocr-home-fix/party/19-home.png) · [详情](../scripts/home_simulator/qa/ocr-home-fix/party/20-detail.png) · [首页复查](../scripts/home_simulator/qa/ocr-home-fix/party/21-home-no-duplicate.png) · [保留的线索](../scripts/home_simulator/qa/ocr-home-fix/party/22-clue-retained.png) |

三家候选的步行估时分别为 5 分 23 秒、5 分 39 秒和 7 分 29 秒，参考人均分别为 36、24、68 元。聚餐的任务提交、选店、选时间和确认均在 App 内操作。核对时为双方填写姓名，保留 OCR 正文和每句话的归属。

## 沪杭苏三日游

在 App 创建日程事项。自动化未能稳定选中旅行线索，两次云端任务由测试网关提交同一份已同步的 OCR 线索。两轮候选的核对、确认和首页同步均在 App 操作。 [创建事项](../scripts/home_simulator/qa/ocr-home-fix/travel/00-create.png)

| 步骤 | 首轮原行程 | 第二轮改期 |
| --- | --- | --- |
| 输入 | [原图](../scripts/home_simulator/qa/ocr-home-fix/travel/a01-original.png) · [接收](../scripts/home_simulator/qa/ocr-home-fix/travel/a02-import.png) | [原图](../scripts/home_simulator/qa/ocr-home-fix/travel/b01-original.png) · [接收](../scripts/home_simulator/qa/ocr-home-fix/travel/b02-import.png) |
| 本机处理 | [OCR](../scripts/home_simulator/qa/ocr-home-fix/travel/a03-ocr.png) · [发言人与授权](../scripts/home_simulator/qa/ocr-home-fix/travel/a04-review.png) · [同步线索](../scripts/home_simulator/qa/ocr-home-fix/travel/a05-clue.png) | [OCR](../scripts/home_simulator/qa/ocr-home-fix/travel/b03-ocr.png) · [发言人与授权](../scripts/home_simulator/qa/ocr-home-fix/travel/b04-review.png) · [同步线索](../scripts/home_simulator/qa/ocr-home-fix/travel/b05-clue.png) |
| 生成和确认 | [等待确认](../scripts/home_simulator/qa/ocr-home-fix/travel/a06-draft.png) · [确认写入](../scripts/home_simulator/qa/ocr-home-fix/travel/a07-confirmed.png) | [等待确认](../scripts/home_simulator/qa/ocr-home-fix/travel/b06-draft.png) · [确认写入](../scripts/home_simulator/qa/ocr-home-fix/travel/b07-confirmed.png) |
| 同步首页 | [首轮首页](../scripts/home_simulator/qa/ocr-home-fix/travel/a08-home.png) | [改期后首页](../scripts/home_simulator/qa/ocr-home-fix/travel/b08-home.png) |

首轮 6 条、改期轮 5 条 OCR 消息与原图的内容和发言归属一致。云端从中生成六项行程。改期确认前西湖集合仍是 10:30，确认后同一卡片改为 11:30。其余五项的卡片标识和时间保持一致，未定的平江路和已撤回的雷峰塔没有进入正式日程。

| 日期 | 改期后的正式安排 | 截图 |
| --- | --- | --- |
| 12 月 1 日 | 上海虹桥 19:40 出发，杭州东站 20:35 抵达 | [当日卡片](../scripts/home_simulator/qa/ocr-home-fix/travel/home-1201.png) |
| 12 月 2 日 | 杭州西湖 11:30 集合，杭州东站 23:10 出发 | [西湖改期](../scripts/home_simulator/qa/ocr-home-fix/travel/home-1202.png) · [跨午夜同屏](../scripts/home_simulator/qa/ocr-home-fix/travel/home-1203.png) |
| 12 月 3 日 | 苏州站 00:50 抵达，苏州博物馆 09:30 | [当日卡片](../scripts/home_simulator/qa/ocr-home-fix/travel/home-1203.png) · [凌晨抵达详情](../scripts/home_simulator/qa/ocr-home-fix/travel/suzhou-detail.png) |

两轮确认后，首页按日期展示正式六项，不再出现归在当天的原截图首句卡。两张原截图对应的聊天文字仍留在线索页。[线索页](../scripts/home_simulator/qa/ocr-home-fix/travel/clues-retained.png)

杭州东站出发的原话只给了车站和时间，模型给标题加了未确认的出发人。OCR 保留的发言人是阿宁。此项记录为旅行标题的后续校对项。
