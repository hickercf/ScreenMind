# 微光 · Android 端侧信息助手

## v0.4.1 内测版：采集悬浮窗

新增事项绑定的无障碍悬浮窗，提供暂停、继续、结束、拖动和收起；聊天页内容变化与滚动可触发本地 OCR、去重与持久化同步。使用同一份事项授权，保存前检查账号、事项和授权标识；暂停期间的页面类型变化也会用于恢复检查。Android14+使用窗口截图避免识别到悬浮窗。

已发布到debug手机更新渠道，可在应用内检查更新。使用方式和边界见 [采集说明](docs/CAPTURE_OVERLAY.md)，实际验收见 [悬浮窗测试报告](docs/CAPTURE_OVERLAY_TEST_REPORT.md)，下载入口和真机操作见 [0.4.1发布记录](docs/APP_041_RELEASE.md)。

## v0.4 三部分集成

已将相邻 `ChronoCapsule/core` 接入本 APP：PP-OCRv6 tiny → 消息结构化 → 统一账号与线索队列 → Cloud Agent。导入聊天截图可保留发言人、消息时间、来源与坐标；普通文字纠错仍可使用。Android11+可在云端事项中明确授权自动记录，再开启系统聊天采集权限。

上传与任务创建均持久化，网络或临时服务故障后继续使用原请求补传，不因上一任务运行而跳过材料。Room v3 提供旧库迁移。需要完整检出 `ChronoCapsule`、`Cloud Agent` 和本目录；先升级网关再发布 APP。详见 [集成协议](docs/THREE_PART_INTEGRATION.md) 与 [本轮验收](docs/THREE_PART_TEST_REPORT.md)。

首发平台为 Android 10 及以上，使用 Kotlin、Jetpack Compose、Room 和内置中文 OCR。手机端可以离线运行，测试账号和组管理由随工程提供的联调后端实现。

## v0.3 云端连接与应用更新

内测版新增启动/前台版本检查、更新页面、下载进度、安装包与签名校验、系统安装确认。云端提供版本接口与首次下载页，支持同服务器或 HTTPS 对象存储分发。服务器部署模板在 `deploy/`，推荐先用 4 核 / 8 GB / 80 GB SSD，无需 GPU；这是待压测的起步配置。

详见 [服务器部署与手机连接](docs/SERVER_DEPLOYMENT.md)、[APP 更新发布流程](docs/APP_UPDATES.md) 与 [更新验证记录](docs/UPDATE_TEST_REPORT.md)。需要首次安装带更新入口的新版，后续才可在 APP 内获取更新。当前公网网关已升级，debug内测渠道已发布0.4.0；手机系统覆盖升级仍需真机验收。

## v0.2 云端事项

新增“云端事项”入口：创建或选择事项、勾选已同步线索、跟踪异步任务、回答澄清、确认正式状态、单独授权日历文件导出。复用同仓库 Cloud Agent 的 Information、Party、Schedule，使用服务端账号隔离工作区。模型可配置为真实服务，界面区分模拟模型与真实模型。

详见 [端云集成说明](docs/AGENT_INTEGRATION.md) 与 [本轮验证记录](docs/AGENT_TEST_REPORT.md)。原有 `rule_demo` 建议仍是单独的规则演示，点击“采纳”只记录反馈。

## 原有能力

- 森林绿视觉风格、深浅主题、首页、线索、设备、我的四个入口。
- 真实账号注册、登录、令牌刷新、退出和加密会话保存。
- 创建测试组、邀请码入组、查看成员、组长移除成员、明确共享和撤回共享。
- 从相册选择图片，或从其他应用分享图片到微光，在端侧识别中文并纠错。
- 读取用户选择的系统日历记录、单次大致位置采样、手动记录。
- 按账号与服务地址隔离本地数据，上传队列、断网重试、版本检测和删除同步。
- 带来源依据的摘要与追问卡片、采纳及忽略反馈。
- 手机通知测试，供指定手表或手环验证通知转发。

原有建议使用 `rule_demo` 规则提供者，界面明确显示“规则演示”；新事项入口使用 Cloud Agent 的模型配置。聊天自动 OCR 使用用户授权的前台窗口事件触发；QQ/微信后台通知采集、穿戴健康 SDK 和腕上按钮回传仍属于后续对接范围。原始截图不上传和长期保存。

## 快速启动

已准备便携工具、模拟器和调试 APK 的 Windows 电脑可以双击本目录的 `START-PC-TEST.bat`。它会启动本地后端、打开安卓模拟器、安装通用调试 APK 并打开微光。全新检出可用 Android Studio 打开本目录，按下文启动联调后端后运行 `debug` 构建。

可以先选“先离线体验 OCR 与页面”，或自行注册账号来测试建组和云端联调。模拟器默认服务地址为 `http://127.0.0.1:8765`，启动脚本已配置转发。关闭模拟器窗口即可结束手机体验；本地后端继续运行供下次使用。启动失败时日志在 `.tools/logs`。

在仓库根目录打开 PowerShell。

```powershell
Set-Location '.\Mobile Client'
powershell -ExecutionPolicy Bypass -File scripts/start-backend.ps1
```

脚本首次创建 `.venv`，安装 `backend/requirements.lock.txt` 及相邻的 `Cloud Agent`。需要 Python 3.12+，请检出完整 ScreenMind 仓库。一个进程同时提供认证、同步与 Agent 接口，默认监听 `127.0.0.1:8765`。浏览器打开 `http://127.0.0.1:8765/docs` 查看接口，`/health` 检查网关状态。真实模型读取 `Cloud Agent/.env`，密钥不进入手机安装包。

连接安卓手机并开启 USB 调试后，在另一个终端执行。

```powershell
& '.tools/sdk/platform-tools/adb.exe' devices
& '.tools/sdk/platform-tools/adb.exe' reverse tcp:8765 tcp:8765
& '.tools/sdk/platform-tools/adb.exe' install -r 'app/build/outputs/apk/pilot/app-pilot.apk'
```

先按下文编译 `assemblePilot` 生成 ARM64 内测包。x86 模拟器或其他支持的架构使用 `app/build/outputs/apk/debug/app-debug.apk`。手机登录页“服务连接”使用 `http://127.0.0.1:8765`。在安卓模拟器中也可以使用端口转发，或把地址改为 `http://10.0.2.2:8765`。在页面内自行注册账号。

使用另一台手机时，同样设置该手机的端口转发。真实远程部署应配置 HTTPS 域名。开发调试包允许 HTTP，发布构建只接受 HTTPS。

暂时没有后端时，可点击“先离线体验 OCR 与页面”。离线内容保留在独立的本机体验空间，登录真实账号后不会自动上传这些内容。

## 编译

本次任务准备的便携工具保存在 `.tools`，没有修改系统 JDK 与全局 PATH。工程也可以直接用 Android Studio 打开，使用兼容的 JDK 17 与 SDK 35。

```powershell
# 当前机器已经准备工具时
powershell -ExecutionPolicy Bypass -File scripts/build.ps1

# 在全新 Windows 环境准备便携工具
python scripts/bootstrap.py
powershell -ExecutionPolicy Bypass -File scripts/build.ps1 -SetupSdk
```

`-SetupSdk` 会安装官方 SDK 软件包并接受相应 SDK 许可。下载按官方 SHA-256 校验。`.tools` 不需要提交给队友或版本仓库。

默认任务包括构建调试 APK、本地单元测试和 Android Lint。生成的 APK 位于 `app/build/outputs/apk/debug/app-debug.apk`。Gradle Wrapper 也提供常规 `gradlew.bat assembleDebug` 入口，需要本机配置正确的 JDK 与 SDK。

Windows 中文目录下请使用 `scripts/build.ps1`：脚本会使用一个空闲盘符作为临时路径别名，结束后自动移除，避免 JDK 17 测试进程无法加载中文路径中的测试类。源文件不移动。直接用 Android Studio 或 Gradle Wrapper 时，建议检出到英文路径。

针对 ARM64 手机的轻量内测构建开启代码与资源压缩，可运行 `& './scripts/build.ps1' -Tasks @('assemblePilot')`。输出位于 `app/build/outputs/apk/pilot/app-pilot.apk`，签名为开发调试签名，可用于内部安装。`pilot` 与 `debug` 允许 HTTP 联调，正式 `release` 保持 HTTPS 要求。最终交付包在 `dist` 中。

## 联调演示顺序

1. 启动后端，用户 A 与 B 分别注册账号。
2. A 在“我的”中创建测试组并生成邀请码，B 用邀请码加入。
3. A 导入截图，校对文字和发生时间，选择允许上传后保存。
4. 确认线索状态变为“已同步”，在首页生成联调建议。
5. 打开依据核对内容，采纳或忽略，刷新后反馈仍然保留。
6. B 的线索列表保持独立。A 从线索卡片选择明确共享，B 才能在组详情看到共享文字。
7. A 撤回共享，刷新 B 的组详情确认移除。
8. 关闭网络后保存允许上传的线索，恢复网络或点击同步，确认没有重复记录。

当前“采纳”记录反馈，不会自动修改外部日历、发送聊天消息或进行支付。

## 项目入口

给队友交接时请使用本仓库的完整源码，包含相邻的 `Cloud Agent` 目录。旧 `weiguang-source-0.1.0.zip` 不包含本轮端云集成。便携工具、构建缓存、本机数据库和密钥不提交到版本仓库。

| 文件或目录 | 用途 |
|---|---|
| `app/src/main/java/cn/weiguang/app/ui` | 主题、页面、卡片、编辑弹层 |
| `app/src/main/java/cn/weiguang/app/data` | Room、会话、网络、同步与数据协议 |
| `app/src/main/java/cn/weiguang/app/capture` | OCR、日历、定位与通知测试 |
| `backend/main.py` | 可运行联调后端与规则提供者 |
| `docs/TEAM_HANDOFF.md` | 队友分工、接口行为、验收与交付要求 |
| `docs/UI_AND_ARCHITECTURE.md` | 页面规格、视觉规范与代码扩展方式 |
| `docs/openapi.json` | 从实际后端导出的 API 描述 |
| `docs/decision.schema.json` | 决策结果结构与允许的动作 |
| `docs/TEST_REPORT.md` | 实测结果与尚需真机确认的项目 |

运行后端测试使用 `& '.venv/Scripts/python.exe' -m unittest backend.test_api backend.test_agent_bridge -v`。可复用的 Android 设备测试保存在 `app/src/androidTest`。先启动后端，再运行 `& './scripts/test-device.ps1' -Serial 'emulator-5554'`，它会构建并安装测试包、设置端口转发、执行测试并拉取截图。替换 Serial 可以指定其他测试设备。该测试会创建随机名称的专用测试账号，覆盖真实页面、端侧中文 OCR 与本地账户隔离。

## AuraFlow 首页联调

### Windows 首次安装前置条件

1. 完整克隆 ScreenMind 仓库，保留同级的 `Mobile Client`、`Cloud Agent` 和 `ChronoCapsule`。安装 Python 3.12 或更新版本，以及用于构建 Android 的 JDK 17，并将 `JAVA_HOME` 指向 JDK 目录。
2. 用 Android Studio 打开 `Mobile Client`。在 **SDK Manager** 中安装 **Android SDK Platform 35**、**Android SDK Build-Tools**、**Android SDK Platform-Tools** 和 **Android Emulator**。用 `Mobile Client/local.properties` 的 `sdk.dir` 或环境变量 `ANDROID_HOME` 指向 SDK 目录。
3. 在 **Device Manager** 中创建名为 `ScreenMind35` 的虚拟设备，选择 Android 15（API 35）x86_64 系统镜像。若 AVD 放在自定义目录，将 `ANDROID_AVD_HOME` 指向包含 `ScreenMind35.ini` 的目录。
4. 从仓库根目录打开 PowerShell，安装后端依赖并构建调试 APK。

   ```powershell
   Set-Location '.\Mobile Client'
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.lock.txt
   .\gradlew.bat :app:assembleDebug
   ```

   如果 Python 安装时只提供了 `python` 命令，用 `python -m venv .venv` 创建虚拟环境。首次安装和构建需要联网。构建产物位于 `Mobile Client/app/build/outputs/apk/debug/app-debug.apk`。

### 启动与首次登录

双击仓库根目录的 [一键启动模拟器.cmd](../一键启动模拟器.cmd)，启动本地网关（`8765`）、后台模拟输入控制台（`8766`）和 Android 模拟器。脚本会安装调试 APK 并配置 `adb reverse`。重复启动会复用运行中的服务和虚拟设备，保留当前场景。启动日志位于 `%LOCALAPPDATA%\ScreenMind\home-simulator`。

首次使用空白虚拟设备时，在[首页事件控制台](http://127.0.0.1:8766/)选择一个场景并点击「发送至本步」。控制台会在 `%LOCALAPPDATA%\ScreenMind\home-simulator\studio-account.json` 生成专用测试账号。用其中的 `username` 和 `password` 登录微光，登录页「服务连接」使用 `http://127.0.0.1:8765`。之后即可在手机首页查看控制台下发的事件。

控制台的「1.2 首页下发」显示时间轴，展开「全部事件」中的卡片可查看详情积木。全场景示例的参考时刻为当日 12:16（UTC+8），模拟凭证和行情仅供联调。

「三日旅行详情」演示一个云端事项生成六张卡片。确认步骤完成后，可按日期展开出发、会合和参观卡片，查看时间区间、路线端点、班次、准备事项和备注。网关随首页卡片下发结构化详情，单张卡片的详情接口也提供 `SCHEDULE_OVERVIEW`。缺失的路线端点、班次和结束时间不填。

用餐和住宿的真实联调可使用[两人的旅行聊天原文](scripts/home_simulator/fixtures/travel-conversation.txt)。云端日程模型读到明确时段和找店要求时，生成带查询条件的候选。确认行程后，`GET /api/v1/events/{eventId}/recommendations` 使用网关的高德 Web 服务配置获取相关候选。住宿卡保留预算及晚到要求供到店前核实。

三张聊天截图从本机 OCR 到首页时间轴、真实高德推荐的操作和结果见[测试报告](docs/%E6%B5%8B%E8%AF%95%E6%8A%A5%E5%91%8A.md)。

### 专项验收

从控制台右上角打开 [专项验收](http://127.0.0.1:8766/acceptance)，选择「一次性定位」「高德聚餐推荐」或「沪杭苏三日游」。点击「运行接口回归」可在独立临时库中检查线索保存、候选确认和首页下发。高德响应与模型输出使用固定测试数据，无需配置 Key。

每个场景下方附有 Android 模拟器截图。定位操作见 [0.4.23 专项验收报告](docs/AURAFLOW_ACCEPTANCE_0423.md)，同一张聚餐截图与两轮旅行聊天的复测见 [OCR 与首页重复卡回归验收](docs/AURAFLOW_OCR_HOME_FIX.md)。

### 手动启动与接口

在本目录启动移动网关，将 `PYTHONPATH` 指向同级的 `Cloud Agent`，用 `WEIGUANG_DB` 指定独立测试库，设置 `SCREENMIND_PROVIDER=mock`。网关命令为 `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765`。在第二个终端运行 `python -m scripts.home_simulator.server`，打开 [首页事件控制台](http://127.0.0.1:8766/)。

首页入口为 `GET /api/v1/home/timeline`，详情入口为 `GET /api/v1/events/{eventId}/detail`，两者复用网关 Bearer 会话。完整接口和参数可在[本地网关接口文档](http://127.0.0.1:8765/docs)查看。SSE 建连与重连先发当前快照，随后发送事件变更。

## 发布前补齐

后端当前使用 SQLite 和单进程内存限流，适合小规模内部联调。公开部署前需由云端同学完成 HTTPS、数据库迁移、集中限流、运维备份、密码找回与上线账户管理。正式上架需配置团队签名并核对届时渠道要求。

OPPO 真机的权限行为、耗电、内存和穿戴显示需要在具体型号上验收。可以先安装本版运行手机功能，穿戴接入独立推进。

