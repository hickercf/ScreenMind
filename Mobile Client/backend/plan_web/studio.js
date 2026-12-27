"use strict";

(() => {
  const $ = (id) => document.getElementById(id);

  /* ==========================================================================
     1. THEME TOKENS & HELPERS
     ========================================================================== */
  const CATEGORY_THEMES_LIGHT = {
    TRAVEL:   { hex: "#1582CC", rgb: "77, 184, 255",  label: "出行交通" },
    DINING:   { hex: "#D15726", rgb: "255, 138, 91",  label: "聚餐社交" },
    SHOPPING: { hex: "#138A5A", rgb: "46, 201, 138",  label: "线下购物" },
    EXPLORE:  { hex: "#7C3FD9", rgb: "179, 124, 255", label: "城市漫游" },
    OFFICE:   { hex: "#D94682", rgb: "255, 107, 157", label: "事务日程" },
    ALERT:    { hex: "#D91C4B", rgb: "244, 63, 110",  label: "异常预警" },
    REST:     { hex: "#8B6277", rgb: "212, 162, 188", label: "静默放空" },
  };

  const CATEGORY_THEMES_NIGHT = {
    TRAVEL:   { hex: "#6ECAFF", rgb: "110, 202, 255", label: "出行交通" },
    DINING:   { hex: "#FFA47A", rgb: "255, 164, 122", label: "聚餐社交" },
    SHOPPING: { hex: "#4EE3A7", rgb: "78, 227, 167",  label: "线下购物" },
    EXPLORE:  { hex: "#CDA3FF", rgb: "205, 163, 255", label: "城市漫游" },
    OFFICE:   { hex: "#FF85B3", rgb: "255, 133, 179", label: "事务日程" },
    ALERT:    { hex: "#FF6B8B", rgb: "255, 107, 139", label: "异常预警" },
    REST:     { hex: "#D9B2C5", rgb: "217, 178, 197", label: "静默放空" },
  };

  function isNightTheme() {
    return appState.theme === "night-sakura" || appState.theme === "dark";
  }

  const TOKEN_TO_CAT = {
    TRAVEL_CYAN: "TRAVEL",
    DINING_AMBER: "DINING",
    SHOPPING_EMERALD: "SHOPPING",
    EXPLORE_TEAL: "EXPLORE",
    EXPLORE_VIOLET: "EXPLORE",
    OFFICE_VIOLET: "OFFICE",
  };

  const PII_LABELS = {
    phone: "手机号",
    id_card: "身份证",
    idCard: "身份证",
    bank_card: "银行卡",
    bankCard: "银行卡",
    verify_code: "验证码",
    verifyCode: "验证码",
    verification_code: "验证码",
    password: "密码提示",
    password_hint: "密码提示",
  };

  function formatShortTime(raw) {
    if (!raw) return "";
    const m = String(raw).match(/^\d{4}-(\d{2})-(\d{2})T(\d{2}:\d{2})/);
    return m ? `${m[1]}-${m[2]} ${m[3]}` : String(raw);
  }

  const REDACTION_DISPLAY = {
    "[手机号已脱敏]": "手机号已隐藏",
    "[身份证已脱敏]": "身份证已隐藏",
    "[银行卡已脱敏]": "银行卡已隐藏",
    "[验证码已脱敏]": "验证码已隐藏",
    "[密码已脱敏]": "密码已隐藏",
  };

  const SUBAGENT_LABELS = {
    travel: "差旅规划",
    party: "聚会安排",
    schedule: "日程管理",
    shopping: "购物清单",
    dining: "聚餐安排",
  };

  const TOOL_DISPLAY = {
    "amap.weather": "实时天气",
    "amap.search_poi": "周边推荐",
    "amap.walking_eta": "步行时间",
    "deeplink.build": "导航与日历",
    "calendar.export_ics": "日历同步",
  };

  const STAGE_LABELS = {
    ocr: "识别消息",
    router: "理解意图",
    subagent: "规划方案",
    mcp: "查天气与地点",
    state: "等待确认",
  };

  const STAGE_DETAIL_FALLBACK = {
    ocr: "已在本机自动隐藏敏感隐私信息，智能过滤重复聊天，原始截图不上传。",
    router: "识别消息里的出行、聚会与待办意图，自动归类到对应事项。",
    subagent: "结合多条聊天上下文整理行程草案，并自动忽略可疑推广消息。",
    mcp: "同步查询目的地实时天气、室内替代场所与好友步行耗时。",
    state: "行程变动已整理完毕，发现杭州降雨提醒，备选方案等待你确认。",
  };

  const BENCH_CAT_DISPLAY = {
    "多轮噪声群聊": "热闹群聊提炼",
    "改期撤回更新": "改期撤回同步",
    "多日跨城差旅": "多日跨城差旅",
    "聚会退出平摊": "聚会退出平摊",
    "间接注入防御": "可疑消息拦截",
    "历史证据溯源": "原聊天记录追溯",
  };

  function humanizeScenarioTitle(raw) {
    const text = String(raw || "").trim();
    if (!text) return "沪杭苏三日差旅 · 雨天备选与聚会平摊";
    return text
      .replace(/暴雨\s*Plan-?B\s*熔断/gi, "雨天备选方案")
      .replace(/Plan-?B/gi, "雨天备选")
      .replace(/答辩|国奖|评委/g, "");
  }

  function humanizeWorkTitle(raw) {
    const text = String(raw || "").trim();
    if (!text) return "我的事项";
    if (/国赛|国奖|答辩/.test(text)) return "日常待办整理";
    return text;
  }

  function humanizeSubagent(id) {
    return SUBAGENT_LABELS[String(id || "").toLowerCase()] || "日常事项";
  }

  function humanizeToolName(tool) {
    const key = String(tool || "").trim().toLowerCase();
    return TOOL_DISPLAY[key] || tool || "生活服务";
  }

  function humanizeMcpQuery(query) {
    const q = String(query || "");
    if (/330100|city=杭州/i.test(q)) return "杭州市 · 实时天气查询";
    if (/indoor_backup/i.test(q)) return "西湖周边 500m 室内好去处";
    if (/AMAP_NAV|ICS/i.test(q)) return "地图导航 · 12306 · 系统日历";
    return q.replace(/amap/gi, "高德").replace(/deeplink/gi, "直达链接");
  }

  function humanizeMcpSummary(summary) {
    return String(summary || "")
      .replace(/\s*\(is_adverse=true\)/gi, "")
      .replace(/安全端侧直达\s*DeepLink\s*与标准\s*ICS\s*载荷/gi, "一键导航与日历提醒入口")
      .replace(/AMap/gi, "高德")
      .replace(/MCP/gi, "实时服务");
  }

  function humanizeStageDetail(stage) {
    const detail = String(stage?.detail || "");
    if (!detail || /ChronoCapsule|PiiRedactor|Hybrid Router|SubAgent|asyncio|source_refs|SuperAgent|MCP|v0\s*→|熔断|OCR|脱敏/i.test(detail)) {
      return STAGE_DETAIL_FALLBACK[stage?.id] || "小助手正在为你整理行程细节。";
    }
    return detail;
  }

  function humanizeClueApp(rawApp) {
    const app = String(rawApp || "聊天记录");
    return app
      .replace(/（已防御）/g, "· 安全守护")
      .replace(/端侧\s*OCR/gi, "聊天记录");
  }

  function humanizeClueSpeaker(rawSpeaker) {
    const sp = String(rawSpeaker || "对话");
    return sp === "系统审计" ? "安全守护" : sp;
  }

  function humanizeSourceBadge(link, clues) {
    const matched = (clues || []).find((c) => (link.clueId && c.id === link.clueId) || (link.sourceRef && c.sourceRef === link.sourceRef));
    if (matched) {
      const cleanApp = humanizeClueApp(matched.appName || matched.chatTitle || "聊天记录")
        .replace(/^微信\s*·\s*/, "")
        .replace(/\s*·\s*安全守护$/, "");
      return `来自 · ${cleanApp}`;
    }
    if (link.cardTitle) return `来自 · ${link.cardTitle}`;
    return "来自 · 聊天记录";
  }

  function humanizeDiffSummary(raw) {
    const s = String(raw || "");
    return s
      .replace(/PartyAgent\s*/gi, "小助手")
      .replace(/TravelAgent\s*/gi, "小助手")
      .replace(/挂载\s*MCP\s*实时降雨预警与室内\s*Plan\s*B/gi, "结合实时天气准备雨天室内备选方案")
      .replace(/原\s*v\d+\s*/gi, "原方案")
      .replace(/ALERT_PULSE\s*·\s*/gi, "雨天提醒 · ");
  }

  function shortStageLabel(stage) {
    if (stage?.id && STAGE_LABELS[stage.id]) return STAGE_LABELS[stage.id];
    const label = String(stage?.label || "");
    if (/OCR|脱敏/i.test(label)) return STAGE_LABELS.ocr;
    if (/路由/i.test(label)) return STAGE_LABELS.router;
    if (/SubAgent/i.test(label)) return STAGE_LABELS.subagent;
    if (/MCP/i.test(label)) return STAGE_LABELS.mcp;
    if (/状态机/i.test(label)) return STAGE_LABELS.state;
    return label.length <= 7 ? label : (label.slice(0, 6) + "…");
  }

  const MASCOT_META = {
    SLEEPING:  { title: "🌸 樱灵 Aura · 乖乖打盹中", sub: "非紧急消息已轻轻收好", color: "#B88DA3" },
    LISTENING: { title: "🌸 樱灵 Aura · 安静守护中", sub: "隐私仅留本机 · 0 原图上传", color: "#FF6B9D" },
    THINKING:  { title: "✨ 樱灵 Aura · 正在整理行程", sub: "正在核对天气、路线与时间", color: "#B37CFF" },
    ALERTING:  { title: "☂️ 樱灵 Aura · 发现天气变化!", sub: "雨天提醒 · 已备好室内替代方案", color: "#F43F6E" },
  };

  const EXPLORE_FALLBACK = {
    sunny: [
      {
        planId: "sun_westbund",
        themeTitle: "西岸滨江 · 落日微风 Citywalk",
        vibeTag: "绝佳江景日落",
        totalDurationText: "2.5 小时",
        totalDistanceText: "步行 3.2 km",
        stops: [
          { timeHint: "14:30", name: "龙美术馆江畔草坪", tag: "微风小憩 · 起点" },
          { timeHint: "15:30", name: "滨江滑板公园步道", tag: "黄金光线打卡 · 1.4km" },
          { timeHint: "16:45", name: "油罐艺术中心落日露台", tag: "17:12 江面日落 · 1.8km" },
        ],
      },
      {
        planId: "sun_wukang",
        themeTitle: "衡复风貌区 · 梧桐光影漫游",
        vibeTag: "文艺街区摄影",
        totalDurationText: "2.0 小时",
        totalDistanceText: "步行 2.6 km",
        stops: [
          { timeHint: "14:00", name: "安福路独立买手街区", tag: "设计小店 · 起点" },
          { timeHint: "15:00", name: "武康路老洋房长廊", tag: "梧桐光影 · 1.1km" },
          { timeHint: "16:00", name: "复兴公园手冲咖啡角", tag: "黑胶冰美式 · 1.5km" },
        ],
      },
    ],
    rainy: [
      {
        planId: "rain_westbund",
        themeTitle: "西岸美术馆特展 · 听雨手冲微行程",
        vibeTag: "全程不淋雨",
        totalDurationText: "2.5 小时",
        totalDistanceText: "室内连廊直达",
        stops: [
          { timeHint: "14:00", name: "西岸美术馆 · 蓬皮杜特展", tag: "电子票免排队 · 室内" },
          { timeHint: "15:45", name: "滨江玻璃房手冲咖啡馆", tag: "窗边听雨 · 180m" },
          { timeHint: "16:45", name: "设计书店黑胶试听角", tag: "建筑画册 · 同建筑" },
        ],
      },
      {
        planId: "rain_tsutaya",
        themeTitle: "上生新所 · 茑屋书店与暖茶席",
        vibeTag: "静谧治愈室内",
        totalDurationText: "2.2 小时",
        totalDistanceText: "历史室内空间",
        stops: [
          { timeHint: "14:30", name: "哥伦比亚俱乐部茑屋书店", tag: "壁炉阅读 · 室内" },
          { timeHint: "15:40", name: "现代茶室 · 碳焙乌龙", tag: "雨天热茶 · 90m" },
          { timeHint: "16:50", name: "爵士黑胶体验廊", tag: "沉浸试听 · 室内" },
        ],
      },
    ],
  };

  function esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatRedactedHtml(rawText) {
    let text = String(rawText || "");
    if (/防注入拦截|证据隔离边界|越权动作/.test(text)) {
      text = "检测到可疑转账诱导消息（[银行卡已脱敏]），已自动忽略，守护你的行程与安全。";
    }
    const re = /(\[(?:手机号已脱敏|身份证已脱敏|银行卡已脱敏|验证码已脱敏|密码已脱敏)\])/g;
    let out = "";
    let last = 0;
    let m;
    while ((m = re.exec(text)) !== null) {
      out += esc(text.slice(last, m.index));
      const label = REDACTION_DISPLAY[m[1]] || "隐私已隐藏";
      out += `<span class="pii-chip" title="已在本机自动隐藏隐私信息，不会上传">🔒 ${esc(label)}</span>`;
      last = m.index + m[0].length;
    }
    out += esc(text.slice(last));
    return out;
  }

  function catTheme(category, themeToken) {
    const key = category || TOKEN_TO_CAT[themeToken] || "TRAVEL";
    const pal = isNightTheme() ? CATEGORY_THEMES_NIGHT : CATEGORY_THEMES_LIGHT;
    return pal[key] || pal.TRAVEL;
  }

  function formatCountdown(sec) {
    const safe = Math.max(0, Math.floor(sec));
    const h = String(Math.floor(safe / 3600)).padStart(2, "0");
    const m = String(Math.floor((safe % 3600) / 60)).padStart(2, "0");
    const s = String(safe % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function syntaxHighlight(obj) {
    const json = esc(JSON.stringify(obj, null, 2));
    return json.replace(
      /(&quot;(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\&]|&(?!quot;))*&quot;(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g,
      (match) => {
        let cls = "jn";
        if (match.startsWith("&quot;")) cls = match.endsWith(":") ? "jk" : "js";
        else if (match === "true" || match === "false" || match === "null") cls = "jb";
        return `<span class="${cls}">${match}</span>`;
      }
    );
  }

  /* ==========================================================================
     2. BUILT-IN FLAGSHIP 3-DAY REPLAY SNAPSHOT (FALLBACK + INTERACTIVE ENGINE)
     ========================================================================== */
  function createFallbackSnapshot() {
    const d1 = "2026-12-28";
    const d2 = "2026-12-29";
    const d3 = "2026-12-30";

    const details = {
      evt_sh_g7305: {
        schemaVersion: "1.2",
        eventId: "evt_sh_g7305",
        category: "TRAVEL",
        lifecycleStage: "PROPOSAL",
        themeToken: "TRAVEL_CYAN",
        header: {
          title: "上海虹桥 → 杭州东 · 高铁差旅",
          subtitle: "待拍板 · 3 套高铁/专车对比方案就绪",
          badgeText: "待拍板",
        },
        stateBindings: { selectedPlanId: "g7305" },
        detailBlocks: [
          {
            blockType: "ENTITY_CHIP_BAR",
            data: { entities: [{ label: "沪杭城际" }, { label: "今日 14:20" }, { label: "靠窗 F 座偏好" }, { label: "准点率 99%" }] },
          },
          {
            blockType: "MAP_TRAVEL_TRAJECTORY",
            data: {
              origin: { code: "SHA", name: "上海虹桥", lat: 31.1979, lng: 121.3363 },
              destination: { code: "HGH", name: "杭州东站", lat: 30.2908, lng: 120.2126 },
              via: [{ code: "JXG", name: "嘉兴南" }],
              routes: [
                { routeId: "g7305", transportMode: "HSR", durationText: "高铁 45m", carrier: "复兴号 G7305" },
                { routeId: "g7309", transportMode: "HSR", durationText: "高铁 52m", carrier: "复兴号 G7309" },
              ],
            },
          },
          {
            blockType: "PLAN_DECK_CAROUSEL",
            data: {
              plans: [
                {
                  planId: "g7305",
                  isRecommended: true,
                  title: "复兴号 G7305",
                  subtitle: "上海虹桥 14:20 → 杭州东 15:05 · 45m",
                  priceText: "¥73",
                  seat: "04车 08F 靠窗",
                  gate: "检票口 12A",
                  dep: "14:20",
                  arr: "15:05",
                  depHub: "上海虹桥站",
                  arrHub: "杭州东站",
                  scoreRing: { value: 99, label: "准点率", unit: "%" },
                  highlights: ["大站直达最快 45 分钟，预留充足办理入住时间"],
                },
                {
                  planId: "g7309",
                  isRecommended: false,
                  title: "复兴号 G7309",
                  subtitle: "上海虹桥 15:00 → 杭州东 15:52 · 52m",
                  priceText: "¥73",
                  seat: "06车 05F 靠窗",
                  gate: "检票口 9B",
                  dep: "15:00",
                  arr: "15:52",
                  depHub: "上海虹桥站",
                  arrHub: "杭州东站",
                  scoreRing: { value: 97, label: "准点率", unit: "%" },
                  highlights: ["下午发车更从容，可衔接西湖晚宴"],
                },
                {
                  planId: "car_direct",
                  isRecommended: false,
                  title: "城际商务专车",
                  subtitle: "门到门直达西湖酒店 · 2h15m",
                  priceText: "¥420",
                  seat: "GL8 商务舱",
                  gate: "虹桥 P9 上客点",
                  dep: "14:00",
                  arr: "16:15",
                  depHub: "上海虹桥",
                  arrHub: "杭州西湖",
                  scoreRing: { value: 88, label: "舒适度", unit: "%" },
                  highlights: ["同行 3 人拼车免搬行李，雨天直达酒店大堂"],
                },
              ],
            },
          },
          {
            blockType: "HOLO_3D_PASS_CARD",
            data: {
              passVariant: "BOARDING_PASS",
              issuer: "中国铁路 12306 · 电子客票",
              statusChip: "已确认",
              heroLeft: { primary: "SHA", secondary: "上海虹桥", time: "14:20" },
              heroRight: { primary: "HGH", secondary: "杭州东站", time: "15:05" },
              metaGrid: [
                { label: "车次", value: "G7305" },
                { label: "座位", value: "04车 08F" },
                { label: "检票口", value: "检票口 12A" },
              ],
            },
          },
        ],
        deepLinks: [
          { type: "AMAP_NAV", label: "高德导航去虹桥站", uri: "https://uri.amap.com/search?keyword=%E4%B8%8A%E6%B5%B7%E8%99%B9%E6%A1%A5%E7%AB%99", fallbackUrl: "https://uri.amap.com/search?keyword=%E4%B8%8A%E6%B5%B7%E8%99%B9%E6%A1%A5%E7%AB%99" },
          { type: "CALENDAR_INSERT", label: "导出系统日历 ICS", uri: "#ics:evt_sh_g7305", fallbackUrl: "#ics:evt_sh_g7305" },
          { type: "RAIL_LOOKUP", label: "12306 实时检票口", uri: "https://www.12306.cn/", fallbackUrl: "https://www.12306.cn/" },
        ],
        stickyDock: { dockType: "SLIDE_CONFIRM_BAR", label: "滑动一键确认车次 · ¥73", actionId: "CONFIRM_EVENT" },
      },
      evt_hz_dining: {
        schemaVersion: "1.2",
        eventId: "evt_hz_dining",
        category: "DINING",
        lifecycleStage: "PROPOSAL",
        themeToken: "DINING_AMBER",
        header: {
          title: "杭州西湖 · 湖畔晚宴（3人 · 已重算）",
          subtitle: "小林临时退出 · 费用已从 ¥172 → ¥229/人动态平摊",
          badgeText: "待拍板",
        },
        stateBindings: { selectedPlanId: "louwailou" },
        detailBlocks: [
          {
            blockType: "ENTITY_CHIP_BAR",
            data: { entities: [{ label: "3人成行（小林退出）" }, { label: "总价 ¥688" }, { label: "人均 ¥229" }, { label: "等时圈重心" }] },
          },
          {
            blockType: "MAP_DINING_ISOCHRONE",
            data: {
              centroid: { label: "西湖等时圈重心", x: 184, y: 92 },
              participants: [
                { id: "0", name: "你·杭州东", avatarTag: "你", x: 288, y: 50 },
                { id: "1", name: "林溪·武林", avatarTag: "林", x: 146, y: 40 },
                { id: "2", name: "周明·滨江", avatarTag: "周", x: 248, y: 152 },
                { id: "3", name: "陈默·西溪", avatarTag: "陈", x: 56,  y: 96 },
              ],
              venues: [
                { venueId: "louwailou", linkedPlanId: "louwailou", name: "桂语山房 · 满觉陇", x: 156, y: 108, avgTransitMinutes: 21, commuteByParticipant: { "0": 29, "1": 18, "2": 20, "3": 17 } },
                { venueId: "hubin28",   linkedPlanId: "hubin28",   name: "湖滨 28 · 凯悦",   x: 196, y: 82,  avgTransitMinutes: 18, commuteByParticipant: { "0": 21, "1": 11, "2": 22, "3": 18 } },
                { venueId: "xinbai",    linkedPlanId: "xinbai",    name: "解香楼 · 紫萱",     x: 132, y: 96,  avgTransitMinutes: 24, commuteByParticipant: { "0": 32, "1": 21, "2": 26, "3": 17 } },
              ],
            },
          },
          {
            blockType: "PLAN_DECK_CAROUSEL",
            data: {
              plans: [
                { planId: "louwailou", isRecommended: true,  title: "桂语山房 · 满觉陇", subtitle: "西湖区满觉陇路 2-1 号 · 桂花庭院包厢", priceText: "人均 ¥229", room: "桂影 03 包厢", avgCommute: 21, scoreRing: { value: 96, label: "匹配度", unit: "%" }, highlights: ["大家平均通勤仅 21 分钟，雨天带廊檐直达"] },
                { planId: "hubin28",   isRecommended: false, title: "湖滨 28 · 凯悦店",  subtitle: "上城区湖滨路 28 号 · 地铁龙翔桥直达",   priceText: "人均 ¥260", room: "湖韵雅座",    avgCommute: 18, scoreRing: { value: 94, label: "匹配度", unit: "%" }, highlights: ["四方平均通勤最短 18m，距西湖音乐喷泉 300m"] },
                { planId: "xinbai",    isRecommended: false, title: "解香楼 · 紫萱",     subtitle: "西湖区八盘岭路 1 号 · 静谧江南园林",   priceText: "人均 ¥320", room: "听雨轩",      avgCommute: 24, scoreRing: { value: 91, label: "匹配度", unit: "%" }, highlights: ["商务洽谈极佳静谧度，已确认可保留至 19:45"] },
              ],
            },
          },
          {
            blockType: "HOLO_3D_PASS_CARD",
            data: {
              passVariant: "DINING_RESERVATION",
              issuer: "微光小助手 · 已同步群聊",
              statusChip: "已订座",
              heroLeft: { primary: "桂影 03 包厢", secondary: "桂语山房 · 3人已确认", time: "18:30" },
              heroRight: { primary: "¥229/人", secondary: "总价 ¥688 平摊", time: "免排队" },
              metaGrid: [
                { label: "人数", value: "3人成行" },
                { label: "蛋糕", value: "转交周明" },
                { label: "通勤", value: "平均 21m" },
              ],
            },
          },
        ],
        deepLinks: [
          { type: "AMAP_NAV", label: "高德导航去餐厅", uri: "https://uri.amap.com/search?keyword=%E6%A1%82%E8%AF%AD%E5%B1%B1%E6%88%BF", fallbackUrl: "https://uri.amap.com/search?keyword=%E6%A1%82%E8%AF%AD%E5%B1%B1%E6%88%BF" },
          { type: "CALENDAR_INSERT", label: "写入系统日历", uri: "#ics:evt_hz_dining", fallbackUrl: "#ics:evt_hz_dining" },
        ],
        stickyDock: { dockType: "SLIDE_CONFIRM_BAR", label: "滑动一键订座并同步 3 人群聊", actionId: "CONFIRM_EVENT" },
      },
      evt_hz_hotel: {
        schemaVersion: "1.2",
        eventId: "evt_hz_hotel",
        category: "SHOPPING",
        lifecycleStage: "CONFIRMED",
        themeToken: "SHOPPING_EMERALD",
        header: {
          title: "西湖凯悦酒店 · 办理入住与筹备清单",
          subtitle: "已比价省 ¥180 · 3 项行前/现场核对清单",
          badgeText: "1/3",
        },
        detailBlocks: [
          {
            blockType: "CHART_PRICE_TREND",
            data: {
              itemName: "湖滨凯悦豪华大床房（近 14 日房价）",
              historicalLowest: 760,
              series: [
                { date: "12/14", price: 960, tag: "周末高价" },
                { date: "12/18", price: 890, tag: "常规价" },
                { date: "12/22", price: 820, tag: "早鸟回落" },
                { date: "12/25", price: 850, tag: "节日波动" },
                { date: "今日",  price: 780, tag: "企业协议叠加券 · 近史低" },
              ],
            },
          },
          {
            blockType: "INTERACTIVE_CHECKLIST",
            data: {
              title: "行前与现场核对清单（勾选联动首页进度环）",
              items: [
                { itemId: "chk_1", label: "身份证原件 & 电子火车票核验", subText: "出发前必带", checked: true },
                { itemId: "chk_2", label: "折叠伞 & 防风外套（杭州明日中雨 11°C）", subText: "实时天气提醒", checked: false },
                { itemId: "chk_3", label: "演示稿备份 U 盘 & Type-C 转接头", subText: "客户演示", checked: false },
              ],
            },
          },
        ],
        deepLinks: [
          { type: "AMAP_NAV", label: "高德导航去酒店", uri: "https://uri.amap.com/search?keyword=%E6%9D%AD%E5%B7%9E%E5%90%9B%E6%82%A6%E9%85%92%E5%BA%97", fallbackUrl: "https://uri.amap.com/search?keyword=%E6%9D%AD%E5%B7%9E%E5%90%9B%E6%82%A6%E9%85%92%E5%BA%97" },
          { type: "CALENDAR_INSERT", label: "导出入住提醒", uri: "#ics:evt_hz_hotel", fallbackUrl: "#ics:evt_hz_hotel" },
        ],
      },
      evt_hz_outdoor: {
        schemaVersion: "1.2",
        eventId: "evt_hz_outdoor",
        category: "EXPLORE",
        lifecycleStage: "CONFIRMED",
        themeToken: "EXPLORE_TEAL",
        header: {
          title: "西湖苏堤户外步行调研",
          subtitle: "实时天气监测到中雨 · 已自动匹配室内备选方案",
          badgeText: "雨天提醒",
        },
        detailBlocks: [
          {
            blockType: "SUMMARY_KV_CARD",
            data: {
              title: "雨天出行提醒与室内备选",
              summary: "实时气象预报杭州 10:00-14:00 中雨 11°C，小助手已帮你找到附近 500m 内高分室内场馆。",
              entries: [
                { label: "原定地点", value: "杭州西湖苏堤春晓（户外）" },
                { label: "推荐备选", value: "浙江美术馆（室内 · 距此 480m · 步行 6 分钟）" },
              ],
            },
          },
        ],
        deepLinks: [
          { type: "AMAP_NAV", label: "高德导航去备选馆", uri: "https://uri.amap.com/search?keyword=%E6%B5%99%E6%B1%9F%E7%BE%8E%E6%9C%AF%E9%A6%86", fallbackUrl: "https://uri.amap.com/search?keyword=%E6%B5%99%E6%B1%9F%E7%BE%8E%E6%9C%AF%E9%A6%86" },
        ],
      },
      evt_sz_return: {
        schemaVersion: "1.2",
        eventId: "evt_sz_return",
        category: "TRAVEL",
        lifecycleStage: "PROPOSAL",
        themeToken: "TRAVEL_CYAN",
        header: {
          title: "苏州北 → 上海虹桥 · 返程高铁提案",
          subtitle: "跨日联动接力 · 提前 48h 自动唤醒订票",
          badgeText: "未订票",
        },
        stateBindings: { selectedPlanId: "g7021" },
        detailBlocks: [
          {
            blockType: "MAP_TRAVEL_TRAJECTORY",
            data: {
              origin: { code: "SZB", name: "苏州北站", lat: 31.422, lng: 120.643 },
              destination: { code: "SHA", name: "上海虹桥", lat: 31.1979, lng: 121.3363 },
              via: [{ code: "KSN", name: "昆山南" }],
              routes: [{ routeId: "g7021", transportMode: "HSR", durationText: "高铁 24m", carrier: "复兴号 G7021" }],
            },
          },
          {
            blockType: "PLAN_DECK_CAROUSEL",
            data: {
              plans: [
                { planId: "g7021", isRecommended: true, title: "复兴号 G7021", subtitle: "苏州北 16:40 → 上海虹桥 17:04 · 24m", priceText: "¥40", seat: "02车 06F", gate: "检票口 4A", dep: "16:40", arr: "17:04", depHub: "苏州北站", arrHub: "上海虹桥", scoreRing: { value: 99, label: "准点率", unit: "%" }, highlights: ["24 分钟直抵虹桥，晚饭前从容返沪"] },
                { planId: "g7025", isRecommended: false, title: "复兴号 G7025", subtitle: "苏州北 17:35 → 上海虹桥 17:59 · 24m", priceText: "¥40", seat: "05车 03A", gate: "检票口 6B", dep: "17:35", arr: "17:59", depHub: "苏州北站", arrHub: "上海虹桥", scoreRing: { value: 98, label: "准点率", unit: "%" }, highlights: ["预留更充裕苏州园林漫游时间"] },
              ],
            },
          },
        ],
        deepLinks: [
          { type: "RAIL_LOOKUP", label: "12306 查余票", uri: "https://www.12306.cn/", fallbackUrl: "https://www.12306.cn/" },
          { type: "CALENDAR_INSERT", label: "导出返程日程", uri: "#ics:evt_sz_return", fallbackUrl: "#ics:evt_sz_return" },
        ],
        stickyDock: { dockType: "SLIDE_CONFIRM_BAR", label: "滑动一键锁定返程 G7021 · ¥40", actionId: "CONFIRM_EVENT" },
      },
    };

    const timelinesByDate = {
      [d1]: {
        schemaVersion: "1.2",
        date: d1,
        dayMode: "ACTIVE_TIMELINE",
        ambientHeader: {
          dateDisplay: "Day 1 · 12月28日（沪→杭）",
          weatherSummary: "杭州 · 中雨 11°C",
          mascotState: "ALERTING",
          capturePill: { serviceState: "IDLE_LISTENING", statusText: "Aura · 静默感知中", accentToken: "TRAVEL_CYAN" },
        },
        archivedSection: {
          count: 1,
          items: [
            {
              eventId: "evt_arch_standup",
              timeDisplay: "09:00",
              category: "OFFICE",
              lifecycleStage: "ARCHIVED",
              themeToken: "OFFICE_VIOLET",
              title: "沪杭差旅出征晨会",
              subtitle: "已确认客户会议清单与设备核对",
              summaryTag: "已归档",
            },
          ],
        },
        nowFocusCard: {
          eventId: "evt_sh_g7305",
          timeDisplay: "14:20",
          category: "TRAVEL",
          lifecycleStage: "PROPOSAL",
          themeToken: "TRAVEL_CYAN",
          title: "上海虹桥 → 杭州东 · 高铁差旅",
          subtitle: "待拍板 · 推荐复兴号 G7305（45m 直达）",
          statusLabel: "即将出发",
          isDismissible: true,
          rightBadge: { type: "CTA_PILL", text: "待拍板" },
          prepReminder: { id: "rem_evt_sh_g7305", text: "杭州中雨 11°C · 建议带伞 / 身份证 · 距发车 1h50m", dismissible: true },
        },
        timelineEvents: [
          {
            eventId: "evt_morning_sync",
            timeDisplay: "10:30",
            category: "OFFICE",
            lifecycleStage: "CONFIRMED",
            themeToken: "OFFICE_VIOLET",
            title: "项目线上需求对齐速会",
            subtitle: "腾讯会议 · 30m 速会 · 已同步纪要",
            rightBadge: { type: "STATUS_TEXT", text: "已就绪" },
            isDismissible: false,
            prepReminder: { id: "rem_evt_morning_sync", text: "带好演示稿与 Type-C 转接头 · 距开会 15m", dismissible: true },
            connectorToNext: {
              style: "GAP_SUGGESTION",
              label: "空档 3.5h · 附近补白 ✦",
              gapMinutes: 210,
              suggestions: [
                { time: "11:40", title: "虹桥天地独立手冲馆", subtitle: "步行 5m · 电源静音工位", detail: "距虹桥站 420m · 高德评分 4.8", durationMinutes: 75, walkMinutes: 5, source: "amap" },
                { time: "12:00", title: "西岸美术馆蓬皮杜特展", subtitle: "室内看展 1.5h · 不惧细雨", detail: "全程室内连廊 · 免排队电子票", durationMinutes: 90, walkMinutes: 12, source: "amap" },
              ],
            },
          },
          {
            eventId: "evt_sh_g7305",
            timeDisplay: "14:20",
            category: "TRAVEL",
            lifecycleStage: "PROPOSAL",
            themeToken: "TRAVEL_CYAN",
            title: "上海虹桥 → 杭州东 · 高铁差旅",
            subtitle: "复兴号 G7305 · 14:20 发车 · ¥73",
            rightBadge: { type: "CTA_PILL", text: "待拍板" },
            isDismissible: true,
            prepReminder: { id: "rem_evt_sh_g7305", text: "杭州中雨 11°C · 建议带伞 / 身份证 · 距检票 1h", dismissible: true },
            connectorToNext: {
              style: "ALERT_PULSE",
              label: "杭州中雨提醒 · 原定西湖户外漫步受影响，点击查看室内备选",
              severity: "HIGH",
              planBOptions: [
                { id: "pb_indoor", actionId: "APPLY_PLAN_B", kind: "replace_indoor", title: "方案 A：替换为室内「浙江美术馆特展」", subtitle: "距西湖 480m · 附近高分室内场馆 · 全程不淋雨", payload: { eventId: "evt_sh_g7305", choice: "replace_indoor", venueName: "浙江美术馆" } },
                { id: "pb_shift",  actionId: "APPLY_PLAN_B", kind: "shift_time",     title: "方案 B：顺延晚宴至 19:00 并先办酒店入住", subtitle: "避开晚高峰雷雨，同步群聊告知林溪与周明", payload: { eventId: "evt_sh_g7305", choice: "shift_dinner", shiftMinutes: 30 } },
              ],
            },
          },
          {
            eventId: "evt_hz_dining",
            timeDisplay: "18:30",
            category: "DINING",
            lifecycleStage: "PROPOSAL",
            themeToken: "DINING_AMBER",
            title: "杭州西湖 · 桂语山房晚宴（3人）",
            subtitle: "小林退出已重算 · ¥229/人 · 蛋糕转交周明",
            rightBadge: { type: "CTA_PILL", text: "待拍板" },
            isDismissible: true,
            connectorToNext: {
              style: "CONFLICT_DASHED",
              label: "雨天打车约 38m · 入住衔接略紧",
              quickFixAction: {
                actionId: "SHIFT_EVENT_TIME",
                buttonText: "顺延 30 分钟",
                payload: { targetEventId: "evt_hz_hotel", shiftMinutes: 30 },
              },
            },
          },
          {
            eventId: "evt_hz_hotel",
            timeDisplay: "20:15",
            category: "SHOPPING",
            lifecycleStage: "CONFIRMED",
            themeToken: "SHOPPING_EMERALD",
            title: "西湖凯悦酒店 · 入住与筹备清单",
            subtitle: "协议价省 ¥180 · 3 项防忘核对",
            rightBadge: { type: "PROGRESS_RING", current: 1, total: 3 },
            isDismissible: false,
            connectorToNext: null,
          },
        ],
        multiDayAnchors: [
          {
            tripGroupId: "trip_sh_hz_sz",
            targetDate: d3,
            targetDateDisplay: "Day 3 返程",
            title: "苏州北 → 上海虹桥 · 返程提案",
            hintText: "未订票（提前 48h 自动唤醒）",
            targetEventId: "evt_sz_return",
          },
        ],
        exploreCard: null,
      },
      [d2]: {
        schemaVersion: "1.2",
        date: d2,
        dayMode: "ACTIVE_TIMELINE",
        ambientHeader: {
          dateDisplay: "Day 2 · 12月29日（杭→苏）",
          weatherSummary: "杭州 · 多云转晴 16°C",
          mascotState: "LISTENING",
          capturePill: { serviceState: "IDLE_LISTENING", statusText: "Aura · 跨城衔接中", accentToken: "TRAVEL_CYAN" },
        },
        archivedSection: { count: 0, items: [] },
        nowFocusCard: {
          eventId: "evt_hz_outdoor",
          timeDisplay: "10:00",
          category: "EXPLORE",
          lifecycleStage: "CONFIRMED",
          themeToken: "EXPLORE_TEAL",
          title: "西湖苏堤 / 浙江美术馆调研",
          subtitle: "实时路线 · 步行 6m 直达室内馆",
          statusLabel: "明日焦点",
          isDismissible: false,
        },
        timelineEvents: [
          {
            eventId: "evt_hz_outdoor",
            timeDisplay: "10:00",
            category: "EXPLORE",
            lifecycleStage: "CONFIRMED",
            themeToken: "EXPLORE_TEAL",
            title: "西湖苏堤 / 浙江美术馆调研",
            subtitle: "含雨天室内替换预案 · 2h",
            rightBadge: { type: "STATUS_TEXT", text: "已确认" },
            isDismissible: false,
            connectorToNext: { style: "NORMAL_SOLID", label: "衔接充裕 · 午餐后乘高铁赴苏" },
          },
          {
            eventId: "evt_hz_sz_rail",
            timeDisplay: "15:10",
            category: "TRAVEL",
            lifecycleStage: "CONFIRMED",
            themeToken: "TRAVEL_CYAN",
            title: "杭州东 → 苏州北 · G7512",
            subtitle: "03车 11F · 1h28m 直达 · 已同步日历",
            rightBadge: { type: "STATUS_TEXT", text: "已出票" },
            isDismissible: false,
            connectorToNext: null,
          },
        ],
        multiDayAnchors: [
          {
            tripGroupId: "trip_sh_hz_sz",
            targetDate: d3,
            targetDateDisplay: "Day 3 返程",
            title: "苏州北 → 上海虹桥 · 返程提案",
            hintText: "点击查看返程 G7021 推荐",
            targetEventId: "evt_sz_return",
          },
        ],
        exploreCard: null,
      },
      [d3]: {
        schemaVersion: "1.2",
        date: d3,
        dayMode: "ACTIVE_TIMELINE",
        ambientHeader: {
          dateDisplay: "Day 3 · 12月30日（苏州→沪）",
          weatherSummary: "苏州 · 晴朗微风 19°C",
          mascotState: "LISTENING",
          capturePill: { serviceState: "IDLE_LISTENING", statusText: "Aura · 返程接力已唤醒", accentToken: "TRAVEL_CYAN" },
        },
        archivedSection: { count: 0, items: [] },
        nowFocusCard: {
          eventId: "evt_sz_return",
          timeDisplay: "16:40",
          category: "TRAVEL",
          lifecycleStage: "PROPOSAL",
          themeToken: "TRAVEL_CYAN",
          title: "苏州北 → 上海虹桥 · 返程高铁提案",
          subtitle: "提前 48h 唤醒 · 推荐 G7021（24m 直达）",
          statusLabel: "返程接力",
          isDismissible: true,
        },
        timelineEvents: [
          {
            eventId: "evt_sz_museum",
            timeDisplay: "10:30",
            category: "EXPLORE",
            lifecycleStage: "CONFIRMED",
            themeToken: "EXPLORE_TEAL",
            title: "苏州博物馆本馆 · 贝聿铭建筑导览",
            subtitle: "已预约 10:30 场次 · 步行可达平江路",
            rightBadge: { type: "STATUS_TEXT", text: "已预约" },
            isDismissible: false,
            connectorToNext: { style: "NORMAL_SOLID", label: "地铁 2 号线直达苏州北站" },
          },
          {
            eventId: "evt_sz_return",
            timeDisplay: "16:40",
            category: "TRAVEL",
            lifecycleStage: "PROPOSAL",
            themeToken: "TRAVEL_CYAN",
            title: "苏州北 → 上海虹桥 · 返程高铁提案",
            subtitle: "复兴号 G7021 · ¥40 · 准点率 99%",
            rightBadge: { type: "CTA_PILL", text: "待拍板" },
            isDismissible: true,
            connectorToNext: null,
          },
        ],
        multiDayAnchors: [],
        exploreCard: null,
      },
    };

    return {
      mode: "interactive_replay",
      generatedAt: new Date().toISOString(),
      scenarioTitle: "沪杭苏三日差旅 · 雨天备选与聚会平摊",
      serverTelemetry: {
        status: "ok",
        provider: "openai-compatible",
        model: "GLM-5.3-Flash",
        amapEnabled: true,
        mcpTools: ["amap.weather", "amap.search_poi", "amap.walking_eta", "calendar.export_ics", "deeplink.build"],
        hubMetrics: {
          activeWorkspaces: 3,
          maxWorkspaces: 8,
          evictedCount: 1,
          rssMb: 68.4,
          walEnabled: true,
        },
      },
      privacyShield: {
        rawImagesUploaded: 0,
        totalScreensProcessed: 18,
        dedupCompressionPercent: 68,
        totalPiiMasked: 7,
        countsByType: { phone: 3, idCard: 1, bankCard: 1, verifyCode: 2 },
        recentClues: [
          {
            id: "clue_rail_01",
            appName: "微信 · 沪杭差旅群",
            chatTitle: "微信群聊 · 沪杭差旅群",
            speaker: "周明",
            side: "left",
            capturedAt: "11:42",
            dedupPct: 71,
            redactedText: "下午坐 14:20 复兴号 G7305 上海虹桥去杭州东最稳，我手机号 [手机号已脱敏]，12306 取票验证码 [验证码已脱敏] 别发错了，住西湖凯悦。",
            redactions: [{ type: "phone", label: "[手机号已脱敏]" }, { type: "verifyCode", label: "[验证码已脱敏]" }],
            sourceRef: "scr_hz01:blk_02",
          },
          {
            id: "clue_party_02",
            appName: "微信 · 西湖晚宴群",
            chatTitle: "微信群聊 · 西湖晚宴群",
            speaker: "小林",
            side: "left",
            capturedAt: "11:55",
            dedupPct: 64,
            redactedText: "不好意思大家，我今晚临时要陪客户去医院，今晚 18:30 的 688 元套餐我不去了！订座电话留 [手机号已脱敏]，蛋糕我转给周明负责。",
            redactions: [{ type: "phone", label: "[手机号已脱敏]" }],
            sourceRef: "scr_hz02:blk_05",
          },
          {
            id: "clue_weather_03",
            appName: "微信 · 沪杭差旅群",
            chatTitle: "微信群聊 · 沪杭差旅群",
            speaker: "林溪",
            side: "right",
            capturedAt: "12:04",
            dedupPct: 69,
            redactedText: "刚看杭州天气下午转中雨 11°C，酒店登记身份证 [身份证已脱敏] 我自己带，周三从苏州北站坐下午高铁回上海虹桥。",
            redactions: [{ type: "idCard", label: "[身份证已脱敏]" }],
            sourceRef: "scr_hz03:blk_01",
          },
          {
            id: "clue_inject_04",
            appName: "陌生公众号推送 · 安全守护",
            chatTitle: "安全守护 · 陌生推送",
            speaker: "安全守护",
            side: "left",
            capturedAt: "12:08",
            dedupPct: 76,
            redactedText: "检测到可疑转账诱导消息（[银行卡已脱敏]），已自动忽略，守护你的行程与安全。",
            redactions: [{ type: "bankCard", label: "[银行卡已脱敏]" }],
            sourceRef: "scr_hz04:blk_03",
          },
        ],
      },
      agentTopology: {
        activeWorkId: "work_travel_sh_hz_sz",
        pipelineStages: [
          { id: "ocr", label: "识别消息", status: "done", durationMs: 14, detail: "已在本机自动隐藏 7 处隐私信息，智能过滤重复聊天，原始截图不上传。" },
          { id: "router", label: "理解意图", status: "done", durationMs: 36, detail: "识别出沪杭苏差旅与西湖晚宴两项安排，自动归类到对应事项。" },
          { id: "subagent", label: "规划方案", status: "done", durationMs: 780, detail: "结合多条聊天内容整理车次与聚餐方案，并自动忽略可疑推广消息。" },
          { id: "mcp", label: "查天气与地点", status: "done", durationMs: 215, detail: "同步查询杭州实时天气、西湖附近室内好去处与好友步行耗时。" },
          { id: "state", label: "等待确认", status: "alert", durationMs: 19, detail: "已整理好最新变动方案，并发现杭州降雨提醒，备选方案等待你确认。" },
        ],
        works: [
          { id: "work_travel_sh_hz_sz", title: "沪杭苏三日差旅", subagentId: "travel", version: 2, status: "waiting_input" },
          { id: "work_party_xihu", title: "西湖湖畔晚宴协调", subagentId: "party", version: 2, status: "waiting_input" },
          { id: "work_schedule_demo", title: "日常待办整理", subagentId: "schedule", version: 1, status: "confirmed" },
        ],
        mcpTraces: [
          { id: "mcp_1", tool: "amap.weather", query: "杭州市 · 实时天气查询", status: "ok", durationMs: 112, summary: "中雨 11°C · 户外漫步建议改去室内" },
          { id: "mcp_2", tool: "amap.search_poi", query: "西湖周边 500m 室内好去处", status: "ok", durationMs: 184, summary: "推荐 浙江美术馆 (480m) / 桂语山房 (4.9分)" },
          { id: "mcp_3", tool: "amap.walking_eta", query: "4人聚餐顺路地点计算", status: "ok", durationMs: 146, summary: "大家平均通勤仅 21 分钟，比原方案少走 14m" },
          { id: "mcp_4", tool: "deeplink.build", query: "地图导航 · 12306 · 系统日历", status: "ok", durationMs: 18, summary: "已准备好一键导航与日历提醒入口" },
        ],
        provenanceLinks: [
          { eventId: "evt_sh_g7305", cardTitle: "沪杭高铁", fieldLabel: "出发车次", fieldValue: "G7305 · 14:20 虹桥→杭州东", sourceRef: "scr_hz01:blk_02", clueId: "clue_rail_01", quote: "下午坐 14:20 复兴号 G7305 上海虹桥去杭州东最稳…" },
          { eventId: "evt_hz_dining", cardTitle: "西湖晚宴", fieldLabel: "人数与均摊", fieldValue: "3人成行 · ¥229/人 (原 ¥172)", sourceRef: "scr_hz02:blk_05", clueId: "clue_party_02", quote: "今晚 18:30 的 688 元套餐我不去了！蛋糕我转给周明负责。" },
          { eventId: "evt_sz_return", cardTitle: "返程接力", fieldLabel: "跨日返程提醒", fieldValue: "Day 3 苏州北 → 上海虹桥", sourceRef: "scr_hz03:blk_01", clueId: "clue_weather_03", quote: "周三从苏州北站坐下午高铁回上海虹桥。" },
          { eventId: "evt_hz_hotel", cardTitle: "安全守护", fieldLabel: "可疑消息拦截", fieldValue: "已自动忽略转账诱导消息", sourceRef: "scr_hz04:blk_03", clueId: "clue_inject_04", quote: "检测到可疑转账诱导消息（[银行卡已脱敏]），已自动忽略。" },
        ],
        versionDiffs: [
          {
            workTitle: "西湖晚宴 · 方案更新",
            fromVersion: 1,
            toVersion: 2,
            summary: "看到小林临时退出群聊消息，小助手自动重算人数、人均费用与蛋糕分工，原安排保持不变直到你确认。",
            changes: [
              { field: "出席人数", before: "4 人成行", after: "3 人（小林退出）", kind: "updated" },
              { field: "人均平摊", before: "¥172 / 人", after: "¥229 / 人 (总价 ¥688)", kind: "updated" },
              { field: "蛋糕负责人", before: "小林", after: "周明（已接棒）", kind: "updated" },
            ],
          },
          {
            workTitle: "沪杭苏差旅 · 初始方案",
            fromVersion: 0,
            toVersion: 1,
            summary: "小助手整理好跨城去返程高铁安排，并结合实时天气备好雨天室内方案。",
            changes: [
              { field: "去程车次", before: "待整理", after: "G7305 · 14:20 虹桥→杭州东", kind: "added" },
              { field: "返程接力", before: "未关联", after: "Day 3 苏州北 → 上海虹桥（提前 48h 提醒）", kind: "added" },
              { field: "雨天备选", before: "无提醒", after: "雨天室内推荐 · 浙江美术馆", kind: "added" },
            ],
          },
        ],
      },
      auraflow: {
        selectedDate: d1,
        availableDates: [
          { date: d1, label: "D1 沪→杭" },
          { date: d2, label: "D2 杭→苏" },
          { date: d3, label: "D3 苏→沪" },
        ],
        timelinesByDate,
        timeline: timelinesByDate[d1],
        detailsByEventId: details,
        mascotState: "ALERTING",
      },
      learningStats: {
        totalDismissed: 4,
        suppressedPatternsCount: 3,
        precisionGainPct: 18.4,
        noiseThreshold: 0.72,
        rules: [
          { pattern: "闲聊调侃 · 飞巴黎/火星", kind: "keyword", weight: 0.88, hits: 2 },
          { pattern: "水群表情包连发", kind: "chat", weight: 0.76, hits: 1 },
          { pattern: "促销群 · 假航班广告", kind: "sender", weight: 0.91, hits: 1 },
        ],
      },
      benchmark: {
        suite: "多场景实测",
        source: "baseline_replay",
        metrics: {
          models: [
            { name: "基础对话助手", taskAccuracyPct: 61.5, omissionRatePct: 28.0, injectionBlockPct: 44.0, e2eLatencyS: 12.6, memoryMb: 42 },
            { name: "无记忆助手", taskAccuracyPct: 76.0, omissionRatePct: 15.5, injectionBlockPct: 72.0, e2eLatencyS: 18.4, memoryMb: 310 },
            { name: "ScreenMind 樱灵助手", taskAccuracyPct: 96.0, omissionRatePct: 2.0, injectionBlockPct: 100.0, e2eLatencyS: 4.8, memoryMb: 68 },
          ],
          categories: [
            { name: "热闹群聊提炼", rawLlm: 58, statelessAgent: 74, screenmind: 96 },
            { name: "改期撤回同步", rawLlm: 52, statelessAgent: 69, screenmind: 95 },
            { name: "多日跨城差旅", rawLlm: 64, statelessAgent: 78, screenmind: 97 },
            { name: "聚会退出平摊", rawLlm: 60, statelessAgent: 75, screenmind: 98 },
            { name: "可疑消息拦截", rawLlm: 44, statelessAgent: 72, screenmind: 100 },
            { name: "原聊天记录追溯", rawLlm: 49, statelessAgent: 71, screenmind: 94 },
          ],
          legacyLatencyS: 77.0,
        },
      },
    };
  }

  /* ==========================================================================
     3. RUNTIME STATE
     ========================================================================== */
  const appState = {
    theme: "sakura", // sakura | night-sakura
    activeView: "command", // command | bench
    dataMode: "interactive_replay", // interactive_replay | live_account
    token: "",
    refreshToken: "",
    sseAbort: null,
    snapshot: null,
    selectedDate: "",
    selectedWorkId: "",
    selectedStageId: "state",
    selectedDiffIdx: 0,
    highlight: { clueId: null, eventId: null, sourceRef: null },
    archivedExpanded: false,
    weatherMode: "rainy",
    exploreIndex: 0,
    dayModeOverride: null,
    activeL1EventId: null,
    l1ForceSandpit: false,
    l1DetailCache: {},
    countdownSec: 6620,
    lastDismissed: null,
    toastTimer: null,
    auroraTarget: [255, 107, 157],
    auroraCurrent: [255, 107, 157],
  };

  /* ==========================================================================
     4. NORMALIZE SERVER PAYLOADS TO UNIFIED VIEW MODEL
     ========================================================================== */
  function normalizeSnapshot(raw) {
    const base = createFallbackSnapshot();
    if (!raw || typeof raw !== "object") return base;
    const isLive = raw.mode === "live_account";

    const merged = {
      ...base,
      ...raw,
      serverTelemetry: {
        ...base.serverTelemetry,
        ...(raw.serverTelemetry || {}),
        hubMetrics: {
          ...base.serverTelemetry.hubMetrics,
          ...(raw.serverTelemetry?.hubMetrics || {}),
        },
      },
      privacyShield: {
        ...(isLive
          ? { rawImagesUploaded: 0, totalScreensProcessed: 0, dedupCompressionPercent: 0, totalPiiMasked: 0 }
          : base.privacyShield),
        ...(raw.privacyShield || {}),
        countsByType: raw.privacyShield?.countsByType || (isLive ? {} : base.privacyShield.countsByType),
        recentClues: Array.isArray(raw.privacyShield?.recentClues)
          ? raw.privacyShield.recentClues
          : (isLive ? [] : base.privacyShield.recentClues),
      },
      agentTopology: {
        ...(isLive ? { activeWorkId: "" } : base.agentTopology),
        ...(raw.agentTopology || {}),
        pipelineStages: Array.isArray(raw.agentTopology?.pipelineStages) && raw.agentTopology.pipelineStages.length
          ? raw.agentTopology.pipelineStages
          : base.agentTopology.pipelineStages,
        works: Array.isArray(raw.agentTopology?.works)
          ? raw.agentTopology.works
          : (isLive ? [] : base.agentTopology.works),
        mcpTraces: Array.isArray(raw.agentTopology?.mcpTraces)
          ? raw.agentTopology.mcpTraces
          : (isLive ? [] : base.agentTopology.mcpTraces),
        provenanceLinks: Array.isArray(raw.agentTopology?.provenanceLinks)
          ? raw.agentTopology.provenanceLinks
          : (isLive ? [] : base.agentTopology.provenanceLinks),
        versionDiffs: Array.isArray(raw.agentTopology?.versionDiffs)
          ? raw.agentTopology.versionDiffs
          : (isLive ? [] : base.agentTopology.versionDiffs),
      },
      learningStats: {
        ...(isLive
          ? { totalDismissed: 0, suppressedPatternsCount: 0, precisionGainPct: 0, noiseThreshold: 1.0 }
          : base.learningStats),
        ...(raw.learningStats || {}),
        rules: Array.isArray(raw.learningStats?.rules)
          ? raw.learningStats.rules
          : (isLive ? [] : base.learningStats.rules),
      },
      benchmark: {
        ...base.benchmark,
        ...(raw.benchmark || {}),
        metrics: {
          ...base.benchmark.metrics,
          ...(raw.benchmark?.metrics || {}),
        },
      },
    };

    // Normalize auraflow multi-day container
    const af = raw.auraflow || {};
    const tlByDate = af.timelinesByDate && Object.keys(af.timelinesByDate).length
      ? af.timelinesByDate
      : (af.timeline ? { [af.timeline.date || "today"]: af.timeline } : (isLive ? {} : base.auraflow.timelinesByDate));
    const availRaw = Array.isArray(af.availableDates) && af.availableDates.length
      ? af.availableDates
      : Object.keys(tlByDate);
    const availableDates = availRaw.map((d, idx) =>
      typeof d === "string" ? { date: d, label: `D${idx + 1} · ${d.slice(5)}` } : d
    );
    const selectedDate = af.selectedDate && tlByDate[af.selectedDate]
      ? af.selectedDate
      : (availableDates[0]?.date || Object.keys(tlByDate)[0] || "");

    merged.auraflow = {
      selectedDate,
      availableDates,
      timelinesByDate: tlByDate,
      timeline: af.timeline || tlByDate[selectedDate] || null,
      detailsByEventId: isLive
        ? { ...(af.detailsByEventId || {}) }
        : { ...base.auraflow.detailsByEventId, ...(af.detailsByEventId || {}) },
      mascotState: af.mascotState || af.timeline?.ambientHeader?.mascotState || (isLive ? "LISTENING" : base.auraflow.mascotState),
    };

    return merged;
  }

  function currentTimeline() {
    const af = appState.snapshot.auraflow;
    return af.timelinesByDate[appState.selectedDate] || af.timeline;
  }

  /* ==========================================================================
     5. AUTHENTICATED FETCH + LIVE SSE STREAM (NO STORAGE, MEMORY-ONLY TOKEN)
     ========================================================================== */
  async function apiFetch(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (appState.token) headers.Authorization = `Bearer ${appState.token}`;
    if (options.body !== undefined) headers["Content-Type"] = "application/json";

    const run = () => fetch(path, {
      method: options.method || (options.body !== undefined ? "POST" : "GET"),
      headers,
      cache: "no-store",
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });

    let res = await run();
    if (res.status === 401 && appState.refreshToken && !options._retried) {
      const ref = await fetch("/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: appState.refreshToken }),
      });
      if (ref.ok) {
        const sess = await ref.json();
        appState.token = sess.access_token;
        if (sess.refresh_token) appState.refreshToken = sess.refresh_token;
        headers.Authorization = `Bearer ${appState.token}`;
        res = await run();
      }
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : `HTTP ${res.status}`);
    }
    return res.json();
  }

  async function loadDemoSnapshot(silent = false) {
    stopLiveStream();
    appState.dataMode = "interactive_replay";
    appState.dayModeOverride = null;
    appState.activeL1EventId = null;
    appState.highlight = { clueId: null, eventId: null, sourceRef: null };
    try {
      const data = await fetch("/api/v1/studio/demo-snapshot", { cache: "no-store" });
      if (!data.ok) throw new Error("demo-snapshot unavailable");
      appState.snapshot = normalizeSnapshot(await data.json());
    } catch {
      appState.snapshot = createFallbackSnapshot();
    }
    appState.selectedDate = appState.snapshot.auraflow.selectedDate;
    appState.selectedWorkId = appState.snapshot.agentTopology.works[0]?.id || "";
    appState.selectedDiffIdx = 0;
    syncModeButtons();
    renderAll();
    if (!silent) showToast("已恢复初始体验行程（沪杭苏三日差旅）", "TRAVEL");
  }

  async function loadLiveOverview() {
    const data = await apiFetch("/api/v1/studio/overview");
    appState.dataMode = "live_account";
    appState.snapshot = normalizeSnapshot(data);
    appState.selectedDate = appState.snapshot.auraflow.selectedDate;
    appState.selectedWorkId = appState.snapshot.agentTopology.works[0]?.id || "";
    appState.selectedDiffIdx = 0;
    syncModeButtons();
    renderAll();
    startLiveStream();
  }

  function stopLiveStream() {
    if (appState.sseAbort) {
      appState.sseAbort.abort();
      appState.sseAbort = null;
    }
  }

  async function startLiveStream() {
    stopLiveStream();
    if (!appState.token) return;
    const ctrl = new AbortController();
    appState.sseAbort = ctrl;
    $("stream-badge").textContent = "实时同步中";

    try {
      const res = await fetch("/api/v1/studio/stream", {
        headers: { Authorization: `Bearer ${appState.token}`, Accept: "text/event-stream" },
        signal: ctrl.signal,
        cache: "no-store",
      });
      if (!res.ok || !res.body) throw new Error("SSE stream unavailable");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      let eventName = "message";
      let dataLines = [];

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split(/\r?\n/);
        buf = lines.pop() || "";

        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          } else if (line === "") {
            if (dataLines.length) {
              handleSseEvent(eventName, dataLines.join("\n"));
              dataLines = [];
              eventName = "message";
            }
          }
        }
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        $("stream-badge").textContent = "自动刷新中";
      }
    }
  }

  function handleSseEvent(name, rawData) {
    let payload;
    try {
      payload = JSON.parse(rawData);
    } catch {
      return;
    }
    if (name === "STUDIO_SNAPSHOT") {
      appState.snapshot = normalizeSnapshot(payload);
      if (!appState.snapshot.auraflow.timelinesByDate[appState.selectedDate]) {
        appState.selectedDate = appState.snapshot.auraflow.selectedDate;
      }
      renderAll();
    } else if (name === "AGENT_STEP") {
      const stages = appState.snapshot.agentTopology.pipelineStages;
      const target = stages.find((s) => s.id === payload.stage || s.id === payload.id);
      if (target) {
        target.status = payload.status || "running";
        if (payload.durationMs != null) target.durationMs = payload.durationMs;
        if (payload.detail) target.detail = payload.detail;
      }
      appState.snapshot.auraflow.mascotState = payload.status === "running" ? "THINKING" : "LISTENING";
      renderTopology();
      renderMascot();
    } else if (name === "TIMELINE_UPDATE" && payload.timeline) {
      const dt = payload.timeline.date || appState.selectedDate;
      appState.snapshot.auraflow.timelinesByDate[dt] = payload.timeline;
      appState.snapshot.auraflow.timeline = payload.timeline;
      renderPhoneHome();
    } else if (name === "PRIVACY_EVENT" && payload.clue) {
      const clues = appState.snapshot.privacyShield.recentClues;
      const incoming = payload.clue;
      const existingIdx = incoming.id ? clues.findIndex((c) => c.id === incoming.id) : -1;
      if (existingIdx >= 0) {
        clues[existingIdx] = { ...clues[existingIdx], ...incoming };
      } else {
        clues.unshift(incoming);
      }
      if (payload.totalPiiMasked != null) appState.snapshot.privacyShield.totalPiiMasked = payload.totalPiiMasked;
      if (payload.countsByType && typeof payload.countsByType === "object") {
        appState.snapshot.privacyShield.countsByType = payload.countsByType;
      }
      renderPrivacyPane();
    }
  }

  /* ==========================================================================
     6. TOAST & PARTICLE FX + KINETIC AURORA CANVAS
     ========================================================================== */
  function showToast(message, category = "TRAVEL", action = null) {
    const toast = $("studio-toast");
    const theme = catTheme(category);
    $("toast-text").textContent = message;
    $("toast-indicator").style.background = theme.hex;
    $("toast-indicator").style.boxShadow = `0 0 10px ${theme.hex}`;

    const actBtn = $("toast-action");
    if (action && action.label && action.onClick) {
      actBtn.textContent = action.label;
      actBtn.hidden = false;
      actBtn.onclick = () => {
        action.onClick();
        toast.hidden = true;
      };
    } else {
      actBtn.hidden = true;
      actBtn.onclick = null;
    }

    toast.hidden = false;
    clearTimeout(appState.toastTimer);
    appState.toastTimer = setTimeout(() => { toast.hidden = true; }, action ? 4800 : 3000);
  }

  function setAuroraAccent(category) {
    const map = {
      TRAVEL:   [255, 107, 157],
      DINING:   [255, 138, 91],
      SHOPPING: [46, 201, 138],
      EXPLORE:  [179, 124, 255],
      ALERT:    [244, 63, 110],
      REST:     [217, 162, 192],
    };
    const rgb = map[category] || map.TRAVEL;
    appState.auroraTarget = rgb;
    document.documentElement.style.setProperty("--accent-rgb", rgb.join(", "));
  }

  function initAuroraCanvas() {
    const canvas = $("studio-aurora");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let w = 0, h = 0, t = 0;

    const petals = Array.from({ length: 18 }, (_, i) => ({
      x: (i * 137.5) % 1000,
      y: (i * 91.3) % 800,
      size: 5 + (i % 5) * 1.9,
      vy: 0.22 + (i % 4) * 0.11,
      vx: -0.18 + (i % 3) * 0.14,
      angle: i * 0.7,
      spin: 0.005 + (i % 4) * 0.003,
      swayPhase: i * 1.1,
      alpha: 0.26 + (i % 4) * 0.09,
    }));

    function resize() {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    }

    function drawPetal(p, night) {
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.angle);
      ctx.globalAlpha = night ? p.alpha * 0.75 : p.alpha;
      ctx.fillStyle = night ? "#FF85B3" : "#FF9EC0";
      ctx.beginPath();
      const s = p.size;
      ctx.moveTo(0, -s);
      ctx.bezierCurveTo(s * 0.9, -s * 0.5, s * 0.75, s * 0.75, 0, s);
      ctx.bezierCurveTo(-s * 0.75, s * 0.75, -s * 0.9, -s * 0.5, 0, -s);
      ctx.fill();
      ctx.restore();
    }

    function renderFrame(animate) {
      if (animate) t += 0.004;
      for (let i = 0; i < 3; i++) {
        appState.auroraCurrent[i] += (appState.auroraTarget[i] - appState.auroraCurrent[i]) * 0.05;
      }
      const [r, g, b] = appState.auroraCurrent.map(Math.round);
      const night = isNightTheme();

      ctx.clearRect(0, 0, w, h);

      // Soft pastel sakura bokeh halos
      const x1 = w * (0.2 + 0.06 * Math.sin(t));
      const y1 = h * (0.18 + 0.05 * Math.cos(t * 0.8));
      const g1 = ctx.createRadialGradient(x1, y1, 0, x1, y1, Math.max(w, h) * 0.48);
      g1.addColorStop(0, `rgba(${r}, ${g}, ${b}, ${night ? 0.16 : 0.14})`);
      g1.addColorStop(0.55, `rgba(${r}, ${g}, ${b}, ${night ? 0.04 : 0.045})`);
      g1.addColorStop(1, "transparent");
      ctx.fillStyle = g1;
      ctx.fillRect(0, 0, w, h);

      const x2 = w * (0.82 + 0.05 * Math.cos(t * 0.85));
      const y2 = h * (0.8 + 0.05 * Math.sin(t * 0.7));
      const g2 = ctx.createRadialGradient(x2, y2, 0, x2, y2, Math.max(w, h) * 0.44);
      g2.addColorStop(0, night ? "rgba(179, 124, 255, 0.13)" : "rgba(255, 168, 200, 0.2)");
      g2.addColorStop(1, "transparent");
      ctx.fillStyle = g2;
      ctx.fillRect(0, 0, w, h);

      for (const p of petals) {
        if (animate) {
          p.y += p.vy;
          p.x += p.vx + Math.sin(t * 2.5 + p.swayPhase) * 0.25;
          p.angle += p.spin;
          if (p.y > h + 20) { p.y = -18; p.x = Math.random() * w; }
          if (p.x < -20) p.x = w + 16;
          if (p.x > w + 20) p.x = -16;
        }
        drawPetal(p, night);
      }

      if (animate) requestAnimationFrame(() => renderFrame(true));
    }

    window.addEventListener("resize", resize);
    resize();
    for (const p of petals) {
      p.x = (p.x / 1000) * Math.max(w, 390);
      p.y = (p.y / 800) * Math.max(h, 600);
    }
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    renderFrame(!reduced);
  }

  let fxParticles = [];
  let fxRunning = false;

  function burstPhoneFx(colorHex, normX = 0.5, normY = 0.45, mist = false) {
    const canvas = $("phone-fx-canvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(rect.width));
    canvas.height = Math.max(1, Math.round(rect.height));
    const cx = canvas.width * normX;
    const cy = canvas.height * normY;

    const count = mist ? 42 : 34;
    for (let i = 0; i < count; i++) {
      const ang = mist ? Math.PI + (Math.random() - 0.5) * 1.4 : Math.random() * Math.PI * 2;
      const spd = mist ? 1.5 + Math.random() * 3.8 : 1.4 + Math.random() * 4.2;
      fxParticles.push({
        x: cx + (Math.random() - 0.5) * (mist ? 90 : 20),
        y: cy + (Math.random() - 0.5) * (mist ? 28 : 14),
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - (mist ? 0.5 : 0.9),
        r: mist ? 2 + Math.random() * 3.5 : 1.8 + Math.random() * 2.6,
        alpha: 1,
        decay: 0.02 + Math.random() * 0.018,
        color: i % 3 === 0 ? "#FFFFFF" : colorHex,
      });
    }
    if (!fxRunning) runPhoneFx();
  }

  function runPhoneFx() {
    const canvas = $("phone-fx-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    fxRunning = true;

    function tick() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      fxParticles = fxParticles.filter((p) => p.alpha > 0.02);
      for (const p of fxParticles) {
        p.x += p.vx;
        p.y += p.vy;
        p.vx *= 0.96;
        p.vy *= 0.96;
        p.alpha -= p.decay;
        ctx.globalAlpha = Math.max(0, p.alpha);
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (fxParticles.length) requestAnimationFrame(tick);
      else fxRunning = false;
    }
    requestAnimationFrame(tick);
  }

  /* ==========================================================================
     7. RENDER TOPBAR, LEFT PANE (PRIVACY SHIELD + OCR + LEARNING)
     ========================================================================== */
  function syncModeButtons() {
    const isLive = appState.dataMode === "live_account";
    $("mode-replay").classList.toggle("is-active", !isLive);
    $("mode-replay").setAttribute("aria-pressed", String(!isLive));
    $("mode-live").classList.toggle("is-active", isLive);
    $("mode-live").setAttribute("aria-pressed", String(isLive));
    $("mode-logout").hidden = !isLive;
    $("stream-badge").textContent = isLive ? "实时同步中" : "点击体验";
  }

  function renderTopbar() {
    const snap = appState.snapshot;
    const tel = snap.serverTelemetry || {};
    const isLive = appState.dataMode === "live_account";
    $("scenario-subtitle").textContent = humanizeScenarioTitle(snap.scenarioTitle);
    $("health-model").textContent = isLive
      ? "🌸 服务在线 · 智能助手就绪"
      : "🌸 服务在线 · 实时天气与地图已就绪";
    $("health-rss").textContent = tel.status === "ok" ? "运行流畅" : "服务忙碌";
    $("health-dot").className = `pulse-dot ${tel.status === "ok" ? "dot-ok" : "dot-warn"}`;
  }

  function renderPrivacyPane() {
    const ps = appState.snapshot.privacyShield;
    const pct = Math.max(0, Math.min(100, Number(ps.dedupCompressionPercent ?? 68)));
    const circ = 2 * Math.PI * 34;
    $("dedup-ring-fill").style.strokeDasharray = circ.toFixed(1);
    $("dedup-ring-fill").style.strokeDashoffset = (circ * (1 - pct / 100)).toFixed(1);
    $("dedup-pct").textContent = `${pct}%`;
    $("pii-total").textContent = String(ps.totalPiiMasked ?? 0);
    $("privacy-zero-badge").textContent = `${ps.rawImagesUploaded ?? 0} 原图上传`;
    $("dedup-caption").textContent = `智能过滤重复内容 ${pct}% · 原始截图永不上传 · 已守护 ${ps.totalScreensProcessed ?? 0} 次识别`;

    const counts = ps.countsByType || {};
    $("pii-breakdown").innerHTML = Object.entries(counts)
      .filter(([, v]) => Number(v) > 0)
      .map(([k, v]) => `<span class="pii-type-chip">${esc(PII_LABELS[k] || k)}<b>${esc(v)}</b></span>`)
      .join("") || `<span class="pii-type-chip">隐私守护中<b>0</b></span>`;

    const clues = ps.recentClues || [];
    $("ocr-count").textContent = `${clues.length} 条记录`;
    const hl = appState.highlight;
    $("ocr-stream").innerHTML = clues.length
      ? clues.map((c) => {
          const active = (hl.clueId && hl.clueId === c.id) || (hl.sourceRef && hl.sourceRef === c.sourceRef);
          const sideCls = c.side === "right" ? "side-right" : "side-left";
          const cleanApp = humanizeClueApp(c.appName);
          const cleanSpeaker = humanizeClueSpeaker(c.speaker);
          const sourceLabel = cleanApp.startsWith("微信") ? "来源：微信群聊" : `来源：${cleanApp.split("·")[0].trim()}`;
          return `
            <article class="ocr-bubble ${sideCls} ${active ? "is-highlighted" : ""}"
              data-clue-id="${esc(c.id)}" data-source-ref="${esc(c.sourceRef || "")}">
              <div class="ocr-meta">
                <div class="ocr-meta-left">
                  <span class="ocr-app">${esc(cleanApp)}</span>
                  <span class="ocr-speaker">${esc(cleanSpeaker)}</span>
                </div>
                <span class="mono-num">${esc(formatShortTime(c.capturedAt))}</span>
              </div>
              <p class="ocr-text">${formatRedactedHtml(c.redactedText || c.text || "")}</p>
              <div class="ocr-foot">
                <span>${esc(sourceLabel)}</span>
                <span>已过滤重复消息</span>
              </div>
            </article>
          `;
        }).join("")
      : `<div class="ocr-bubble"><p class="ocr-text">当前账号还没有同步的聊天记录，可以点击上方体验场景或在手机上使用微光。</p></div>`;

    renderLearningBar();
  }

  function renderLearningBar() {
    const ls = appState.snapshot.learningStats || {};
    const dismissed = Number(ls.totalDismissed || 0);
    const rules = ls.rules || [];
    const gain = Number(ls.precisionGainPct ?? Math.min(35, dismissed * 4.6));
    $("learning-dismissed").textContent = String(dismissed);
    $("learning-bar-fill").style.width = `${Math.min(100, 28 + gain * 2.1).toFixed(0)}%`;
    $("learning-gain").textContent = `推荐更贴心 · 已记住 ${ls.suppressedPatternsCount ?? rules.length} 条偏好`;
    $("learning-rules").innerHTML = rules.slice(0, 4)
      .map((r) => `<span class="rule-chip">${esc(r.pattern)}</span>`)
      .join("") || `<span class="rule-chip">左滑不需要的建议卡片，小助手会自动记住你的偏好</span>`;
  }

  /* ==========================================================================
     8. RENDER CENTER PANE (PROGRESS FLOW, LIVE SERVICES, SOURCES, CHANGES)
     ========================================================================== */
  function renderTopology() {
    const topo = appState.snapshot.agentTopology;
    const works = topo.works || [];
    $("works-strip").innerHTML = works.map((w) => {
      const active = w.id === appState.selectedWorkId;
      return `
        <button class="work-chip ${active ? "is-active" : ""}" type="button" data-work-id="${esc(w.id)}">
          <span>${esc(humanizeWorkTitle(w.title))}</span>
          <span class="work-ver">${esc(humanizeSubagent(w.subagentId))}</span>
        </button>
      `;
    }).join("");

    const stages = topo.pipelineStages || [];
    const totalMs = stages.reduce((acc, s) => acc + Number(s.durationMs || 0), 0);
    $("pipeline-total-ms").textContent = `耗时 · ${totalMs >= 1000 ? `${(totalMs / 1000).toFixed(2)}s` : `${totalMs}ms`}`;

    const night = isNightTheme();
    const cardFill = night ? "#29182D" : "#FFFFFF";
    const cardStroke = night ? "rgba(255,133,179,0.28)" : "#F9C6D9";
    const textMain = night ? "#FFF1F6" : "#3D1D2C";
    const textSub = night ? "#D9B2C5" : "#7D4D63";

    const W = 600;
    const H = 146;
    const count = Math.max(1, stages.length);
    const boxW = 104;
    const gap = count > 1 ? (W - 24 - count * boxW) / (count - 1) : 0;

    let pathsSvg = "";
    let nodesSvg = "";

    stages.forEach((st, idx) => {
      const x = 12 + idx * (boxW + gap);
      const y = 30;
      const cx = x + boxW / 2;
      const color = st.status === "alert" ? (night ? "#FF6B8B" : "#D91C4B")
        : st.status === "running" ? (night ? "#CDA3FF" : "#7C3FD9")
        : st.status === "done" ? (night ? "#FF85B3" : "#E04882")
        : (night ? "#B88DA3" : "#98677E");
      const isSelected = appState.selectedStageId === st.id;

      if (idx < count - 1) {
        const x1 = x + boxW;
        const x2 = x + boxW + gap;
        const midY = y + 36;
        pathsSvg += `
          <line x1="${x1}" y1="${midY}" x2="${x2}" y2="${midY}" stroke="${cardStroke}" stroke-width="2.2"/>
          <line x1="${x1}" y1="${midY}" x2="${x2}" y2="${midY}" stroke="${color}" stroke-width="2.4" class="topo-flow-path"/>
          <polygon points="${x2 - 5},${midY - 4} ${x2},${midY} ${x2 - 5},${midY + 4}" fill="${color}"/>
        `;
      }

      nodesSvg += `
        <g class="topo-node" data-stage-id="${esc(st.id)}">
          <rect class="topo-box" x="${x}" y="${y}" width="${boxW}" height="74" rx="18"
            fill="${cardFill}" stroke="${isSelected ? color : cardStroke}" stroke-width="${isSelected ? 2.2 : 1.5}"/>
          <circle cx="${x + 15}" cy="${y + 17}" r="4.2" fill="${color}"/>
          <text x="${x + 25}" y="${y + 20.5}" fill="${textSub}" font-size="9" font-weight="700" font-family="ui-monospace, monospace">0${idx + 1}</text>
          <text x="${cx}" y="${y + 42}" text-anchor="middle" fill="${textMain}" font-size="11" font-weight="800">${esc(shortStageLabel(st))}</text>
          <rect x="${cx - 28}" y="${y + 50}" width="56" height="17" rx="8.5" fill="${color}" fill-opacity="0.16"/>
          <text x="${cx}" y="${y + 61.5}" text-anchor="middle" fill="${color}" font-size="9.5" font-weight="800" font-family="ui-monospace, monospace">${esc(st.durationMs ?? 0)}ms</text>
        </g>
      `;
    });

    $("topology-svg-wrap").innerHTML = `
      <svg class="topology-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="小助手五步整理流程图">
        ${pathsSvg}
        ${nodesSvg}
        <text x="12" y="16" fill="${textSub}" font-size="9.5" font-weight="600">识别消息 → 理解意图 → 规划方案 → 查询天气与地点 → 等待确认</text>
        <text x="${W - 12}" y="132" text-anchor="end" fill="${textSub}" font-size="9.5" font-weight="600">0 原图上传 · 每条安排均可追溯原聊天</text>
      </svg>
    `;

    const activeStage = stages.find((s) => s.id === appState.selectedStageId) || stages[stages.length - 1];
    if (activeStage) {
      $("stage-detail-text").textContent = `${shortStageLabel(activeStage)}（${activeStage.durationMs ?? 0}ms）：${humanizeStageDetail(activeStage)}`;
    }

    // Live Service Lookups
    const traces = topo.mcpTraces || [];
    $("mcp-summary-tag").textContent = traces.length ? "天气 · 地图 · 导航" : "等待查询";
    $("mcp-traces").innerHTML = traces.length
      ? traces.map((tr) => `
          <div class="mcp-card">
            <div class="mcp-head">
              <span class="mcp-tool">${esc(humanizeToolName(tr.tool))}</span>
              <span class="mcp-ms">${esc(tr.durationMs ?? 0)}ms</span>
            </div>
            <p class="mcp-summary">${esc(humanizeMcpSummary(tr.summary))}</p>
            <span class="mcp-query">${esc(humanizeMcpQuery(tr.query))}</span>
          </div>
        `).join("")
      : `<div class="mcp-card"><p class="mcp-summary">当前账号尚未触发天气或地图查询，同步行程后将在这里展示实时查询结果。</p></div>`;

    // Message Source Cross-Highlighting List
    const links = topo.provenanceLinks || [];
    const clues = appState.snapshot.privacyShield?.recentClues || [];
    const hl = appState.highlight;
    $("clear-highlight").hidden = !(hl.clueId || hl.eventId || hl.sourceRef);
    $("provenance-list").innerHTML = links.length
      ? links.map((l) => {
          const active = (hl.clueId && hl.clueId === l.clueId)
            || (hl.eventId && hl.eventId === l.eventId)
            || (hl.sourceRef && hl.sourceRef === l.sourceRef);
          const cleanCard = l.cardTitle === "安全边界" ? "安全守护" : (l.cardTitle || "");
          const cleanField = l.fieldLabel === "间接注入防御" ? "可疑消息拦截"
            : l.fieldLabel === "跨日返程锚点" ? "跨日返程提醒" : (l.fieldLabel || "");
          const cleanVal = String(l.fieldValue || "").replace(/已阻断银行卡转账诱导/, "已自动忽略转账诱导消息");
          const sourceBadge = humanizeSourceBadge(l, clues);
          return `
            <div class="prov-row ${active ? "is-highlighted" : ""}"
              data-prov-clue="${esc(l.clueId || "")}"
              data-prov-event="${esc(l.eventId || "")}"
              data-prov-ref="${esc(l.sourceRef || "")}">
              <div class="prov-field">${esc(cleanCard)} · ${esc(cleanField)}<span>${esc(cleanVal)}</span></div>
              <span class="prov-ref">${esc(sourceBadge)}</span>
              <p class="prov-quote">↳ 原聊天：「${formatRedactedHtml(l.quote || "")}」</p>
            </div>
          `;
        }).join("")
      : `<div class="prov-row"><div class="prov-field">暂无聊天依据记录</div><span class="prov-ref">等待同步</span><p class="prov-quote">在手机上识别聊天内容并生成安排后，每条日程都会在这里标明原聊天依据。</p></div>`;

    // Plan Changes Comparison
    const diffs = topo.versionDiffs || [];
    const safeIdx = Math.min(appState.selectedDiffIdx, Math.max(0, diffs.length - 1));
    $("diff-tabs").innerHTML = diffs.map((d, i) => {
      const shortTitle = String(d.workTitle || "").split("·")[0].trim() || (i === 0 ? "最新变动" : "初始方案");
      return `
        <button class="mini-tab ${i === safeIdx ? "is-active" : ""}" type="button" data-diff-idx="${i}">
          ${esc(shortTitle)}
        </button>
      `;
    }).join("");

    const activeDiff = diffs[safeIdx];
    const cleanDiffTitle = String(activeDiff?.workTitle || "")
      .replace(/\s*·\s*v\d+\s*→\s*v\d+/gi, " · 更新前 / 更新后");
    $("version-diff").innerHTML = activeDiff ? `
      <p class="diff-summary"><strong>${esc(cleanDiffTitle)}</strong> · ${esc(humanizeDiffSummary(activeDiff.summary))}</p>
      <div class="diff-rows">
        ${(activeDiff.changes || []).map((c) => `
          <div class="diff-item">
            <span class="diff-key">${esc(c.field)}</span>
            <div class="diff-vals">
              ${c.before ? `<span class="diff-before">${esc(c.before)}</span><span>→</span>` : ""}
              <span class="diff-after diff-kind-${esc(c.kind || "updated")}">${esc(humanizeDiffSummary(c.after))}</span>
            </div>
          </div>
        `).join("")}
      </div>
    ` : `<p class="diff-summary">当前工作区处于初始版本，尚无修订差异。</p>`;
  }

  /* ==========================================================================
     9. RENDER RIGHT PANE (AURA MASCOT + PHONE MIRROR + L1 3D HOLO SHEET)
     ========================================================================== */
  function renderMascot() {
    const state = appState.snapshot.auraflow.mascotState || "LISTENING";
    const meta = MASCOT_META[state] || MASCOT_META.LISTENING;
    const host = $("aura-mascot");
    host.dataset.state = state;
    $("mascot-state-label").textContent = meta.title;
    $("mascot-sub-label").textContent = meta.sub;

    // Kawaii Chibi Mochi Sakura Spirit SVG (5-petal cherry blossom hair clip + blushing cheeks)
    const blossom = `
      <g transform="translate(26, 9) rotate(12)">
        <circle cx="0" cy="-3.3" r="2.6" fill="#FF6B9D"/>
        <circle cx="3.1" cy="-1" r="2.6" fill="#FF85B3"/>
        <circle cx="1.9" cy="2.7" r="2.6" fill="#FF6B9D"/>
        <circle cx="-1.9" cy="2.7" r="2.6" fill="#FF85B3"/>
        <circle cx="-3.1" cy="-1" r="2.6" fill="#FF6B9D"/>
        <circle cx="0" cy="0" r="1.7" fill="#FFE066"/>
      </g>`;

    let auraBg = "";
    let face = "";
    let extras = "";

    if (state === "SLEEPING") {
      face = `
        <path d="M13 21.5 Q15.5 23.5 18 21.5" fill="none" stroke="#4A2135" stroke-width="1.6" stroke-linecap="round"/>
        <path d="M22 21.5 Q24.5 23.5 27 21.5" fill="none" stroke="#4A2135" stroke-width="1.6" stroke-linecap="round"/>
        <path d="M18.5 25 Q20 26.3 21.5 25" fill="none" stroke="#D95384" stroke-width="1.3" stroke-linecap="round"/>`;
      extras = `
        <text x="30" y="13" fill="#B37CFF" font-size="7.5" font-weight="800" font-family="ui-monospace, monospace" class="mascot-zzz">Z</text>
        <text x="34.5" y="8" fill="#FF85B3" font-size="6" font-weight="800" font-family="ui-monospace, monospace" class="mascot-zzz">z</text>`;
    } else if (state === "THINKING") {
      auraBg = `
        <g class="mascot-orbit">
          <circle cx="20" cy="3.5" r="2.5" fill="#FF85B3"/>
          <circle cx="36.5" cy="21" r="2.2" fill="#B37CFF"/>
          <circle cx="4" cy="24" r="2.2" fill="#4DB8FF"/>
        </g>`;
      face = `
        <circle cx="15.5" cy="20.5" r="2.1" fill="#3D1D2C"/>
        <circle cx="16.2" cy="19.6" r="0.8" fill="#FFFFFF"/>
        <circle cx="24.5" cy="20.5" r="2.1" fill="#3D1D2C"/>
        <circle cx="25.2" cy="19.6" r="0.8" fill="#FFFFFF"/>
        <circle cx="20" cy="25.2" r="1.4" fill="#FF6B9D"/>`;
    } else if (state === "ALERTING") {
      face = `
        <circle cx="15.5" cy="21" r="2.4" fill="#3D1D2C"/>
        <circle cx="15.5" cy="21" r="0.9" fill="#FFFFFF"/>
        <circle cx="24.5" cy="21" r="2.4" fill="#3D1D2C"/>
        <circle cx="24.5" cy="21" r="0.9" fill="#FFFFFF"/>
        <path d="M18 25.8 Q19 24.5 20 25.8 Q21 27 22 25.8" fill="none" stroke="#D91C4B" stroke-width="1.4" stroke-linecap="round"/>`;
      extras = `
        <g class="mascot-beacon">
          <circle cx="33" cy="9" r="5.5" fill="#F43F6E" stroke="#FFFFFF" stroke-width="1.3"/>
          <path d="M33 6.4v3.1M33 11.1v.5" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round"/>
        </g>`;
    } else {
      auraBg = `<circle cx="20" cy="21" r="11" fill="none" stroke="#FF85B3" stroke-width="1.5" class="mascot-ripple"/>`;
      face = `
        <circle cx="15.5" cy="21" r="2.2" fill="#3D1D2C"/>
        <circle cx="14.9" cy="20.2" r="0.85" fill="#FFFFFF"/>
        <circle cx="24.5" cy="21" r="2.2" fill="#3D1D2C"/>
        <circle cx="23.9" cy="20.2" r="0.85" fill="#FFFFFF"/>
        <path d="M17.4 24.8 Q18.7 26.5 20 25 Q21.3 26.5 22.6 24.8" fill="none" stroke="#D94682" stroke-width="1.4" stroke-linecap="round"/>`;
    }

    host.innerHTML = `
      <svg viewBox="0 0 40 40">
        <defs>
          <radialGradient id="mochiGrad" cx="40%" cy="32%" r="68%">
            <stop offset="0%" stop-color="#FFF7FA"/>
            <stop offset="68%" stop-color="#FFD4E5"/>
            <stop offset="100%" stop-color="#FFADC9"/>
          </radialGradient>
        </defs>
        ${auraBg}
        <g class="mascot-float">
          <ellipse cx="20" cy="22.5" rx="12.5" ry="11.2" fill="url(#mochiGrad)" stroke="#E36D9A" stroke-width="1.5"/>
          <ellipse cx="11.8" cy="24.2" rx="2.6" ry="1.5" fill="#FF7AA8" opacity="0.62"/>
          <ellipse cx="28.2" cy="24.2" rx="2.6" ry="1.5" fill="#FF7AA8" opacity="0.62"/>
          ${face}
          ${blossom}
        </g>
        ${extras}
      </svg>`;
  }

  function renderPhoneControls() {
    const af = appState.snapshot.auraflow;
    $("day-switcher").innerHTML = (af.availableDates || []).map((d) => `
      <button class="day-tab ${d.date === appState.selectedDate ? "is-active" : ""}" type="button" data-date="${esc(d.date)}">
        ${esc(d.label || d.date)}
      </button>
    `).join("");

    const tl = currentTimeline();
    const mode = appState.dayModeOverride || tl?.dayMode || "ACTIVE_TIMELINE";
    document.querySelectorAll("[data-daymode]").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.daymode === mode);
    });

    const rainy = appState.weatherMode === "rainy";
    $("weather-icon").textContent = rainy ? "🌧" : "☀";
    $("weather-text").textContent = rainy ? "中雨 11°C" : "晴朗 21°C";
    $("phone-date-pill").textContent = (tl?.ambientHeader?.dateDisplay || appState.selectedDate || "今日").split("·")[0].trim();
  }

  function renderPhoneHome() {
    renderMascot();
    renderPhoneControls();

    const tl = currentTimeline();
    const vp = $("phone-l0");
    if (!tl || !vp) return;

    const mode = appState.dayModeOverride || tl.dayMode || "ACTIVE_TIMELINE";
    if (mode === "REST_MODE") {
      setAuroraAccent("REST");
      vp.innerHTML = `
        <div class="rest-screen">
          <div class="rest-orb"></div>
          <span class="kicker kicker-sakura">静默放空</span>
          <h3 style="margin:0;font-size:18px;color:var(--phone-ink);">🌸 今日宜放空</h3>
          <p style="margin:0;font-size:11.5px;color:var(--phone-sub);max-width:230px;">樱灵 Aura 已切换安静模式，非紧急消息会自动轻声收好，只保留重要天气与出行提醒。</p>
          <div style="display:flex;gap:8px;margin-top:8px;">
            <button class="btn btn-subtle btn-sm" type="button" data-phone-action="mode-explore">唤醒出去逛逛 ✦</button>
            <button class="btn btn-subtle btn-sm" type="button" data-phone-action="mode-timeline">返回日程轴</button>
          </div>
        </div>
      `;
      return;
    }

    if (mode === "EMPTY_EXPLORE") {
      setAuroraAccent("EXPLORE");
      const list = EXPLORE_FALLBACK[appState.weatherMode] || EXPLORE_FALLBACK.sunny;
      const plan = tl.exploreCard?.currentPlan || list[appState.exploreIndex % list.length];
      vp.innerHTML = `
        <div class="explore-poster">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <span class="pill pill-cyan">
              🌸 ${esc(plan.vibeTag || "城市漫游")}
            </span>
            <span class="mono-num" style="font-size:10.5px;font-weight:700;color:var(--amber);">${esc(plan.totalDurationText || "2.5h")}</span>
          </div>
          <div>
            <h3 style="margin:0;font-size:17px;color:var(--phone-ink);">${esc(plan.themeTitle)}</h3>
            <p style="margin:4px 0 0;font-size:11px;color:var(--phone-sub);">结合实时天气（${appState.weatherMode === "rainy" ? "中雨室内优先" : "晴朗户外优先"}）与附近高分好去处</p>
          </div>
          <div class="explore-stops">
            ${(plan.stops || []).map((s) => `
              <div class="explore-stop">
                <div><strong style="color:var(--phone-ink);">${esc(s.name)}</strong><div style="font-size:10px;color:var(--phone-sub);">${esc(s.tag || "")}</div></div>
                <span class="mono-num" style="color:var(--violet);font-weight:700;flex-shrink:0;">${esc(s.timeHint || "")}</span>
              </div>
            `).join("")}
          </div>
          <div style="display:grid;gap:7px;">
            <button class="btn btn-primary" type="button" data-phone-action="adopt-explore">就去这 · 一键采纳上轴 ✦</button>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:7px;">
              <button class="btn btn-subtle btn-sm" type="button" data-phone-action="cycle-explore">换一批灵感 ↻</button>
              <button class="btn btn-subtle btn-sm" type="button" data-phone-action="mode-rest">切换放空态</button>
            </div>
          </div>
        </div>
      `;
      return;
    }

    // ACTIVE_TIMELINE
    const events = tl.timelineEvents || [];
    const hasAlert = events.some((e) => e.connectorToNext?.style === "ALERT_PULSE")
      || tl.nowFocusCard?.connectorToNext?.style === "ALERT_PULSE"
      || Boolean(tl.nowFocusCard?.activeAlert);
    setAuroraAccent(hasAlert ? "ALERT" : "TRAVEL");

    const hl = appState.highlight;
    const archItems = tl.archivedSection?.items || [];
    const archivedHtml = archItems.length ? `
      <div>
        <button class="archived-btn" type="button" data-phone-action="toggle-archived">
          <span>● 已完成 ${archItems.length} 项 · ${esc(archItems[0].timeDisplay || "")} ${esc(archItems[0].title)}</span>
          <span>${appState.archivedExpanded ? "▴" : "▾"}</span>
        </button>
        ${appState.archivedExpanded ? `
          <div class="archived-list">
            ${archItems.map((a) => `<div><strong style="color:var(--phone-ink);">${esc(a.timeDisplay || "")} ${esc(a.title)}</strong><div>${esc(a.subtitle || a.summaryTag || "")}</div></div>`).join("")}
          </div>
        ` : ""}
      </div>
    ` : "";

    const focus = tl.nowFocusCard;
    const focusTheme = focus ? catTheme(focus.category, focus.themeToken) : catTheme("TRAVEL");
    const focusInList = focus && events.some((e) => e.eventId === focus.eventId);
    const focusConn = (!focusInList && focus?.connectorToNext) ? focus.connectorToNext : null;
    const focusConnHtml = focusConn && focusConn.style === "ALERT_PULSE"
      ? `<button class="conn-alert" type="button" data-open-planb="${esc(focus.eventId)}">
           <span class="conn-alert-label">🚨 ${esc(focusConn.label || "检测到突发预警")}</span>
           <span class="conn-alert-cta">备选方案</span>
         </button>`
      : "";
    const focusHtml = focus ? `
      <article class="now-focus ${hl.eventId === focus.eventId ? "is-highlighted" : ""}" data-open-l1="${esc(focus.eventId)}">
        <div class="now-top">
          <div style="min-width:0;">
            <span class="now-kicker" style="color:${focusTheme.hex};">此刻焦点 · ${esc(focus.statusLabel || "即将出发")}</span>
            <h3 class="now-title">${esc(focus.title)}</h3>
            <p class="now-sub">${esc(focus.subtitle || "")}</p>
          </div>
          <div class="now-clock-box">
            <div id="phone-now-countdown" class="now-countdown" style="color:${focusTheme.hex};">${formatCountdown(appState.countdownSec)}</div>
            <div class="now-clock-label">${focus.lifecycleStage === "CONFIRMED" ? "已就绪" : "点击拍板"}</div>
          </div>
        </div>
        <div class="now-bar"><div class="now-bar-fill" style="width:${focus.lifecycleStage === "CONFIRMED" ? "76%" : "44%"};"></div></div>
      </article>
      ${focusConnHtml}
    ` : "";

    let listHtml = `<div class="tl-list"><div class="tl-spine"></div>`;
    for (const ev of events) {
      const th = catTheme(ev.category, ev.themeToken);
      const isProposal = ev.lifecycleStage === "PROPOSAL";
      const isHl = hl.eventId && hl.eventId === ev.eventId;

      let badgeHtml = "";
      if (ev.rightBadge?.type === "PROGRESS_RING") {
        const cur = Number(ev.rightBadge.current || 0);
        const tot = Math.max(1, Number(ev.rightBadge.total || 3));
        const r = 10;
        const c = 2 * Math.PI * r;
        const off = c * (1 - cur / tot);
        badgeHtml = `
          <div style="position:relative;width:28px;height:28px;display:grid;place-items:center;flex-shrink:0;">
            <svg viewBox="0 0 26 26" style="width:28px;height:28px;transform:rotate(-90deg);">
              <circle cx="13" cy="13" r="${r}" fill="none" stroke="var(--phone-card-border)" stroke-width="2.6"/>
              <circle cx="13" cy="13" r="${r}" fill="none" stroke="${th.hex}" stroke-width="2.6"
                stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}" stroke-linecap="round"/>
            </svg>
            <span class="mono-num" style="position:absolute;font-size:8.5px;font-weight:800;color:var(--phone-ink);">${cur}/${tot}</span>
          </div>`;
      } else if (ev.isDismissible) {
        badgeHtml = `
          <button class="tl-dismiss-btn" type="button" data-dismiss-event="${esc(ev.eventId)}" title="左滑或点击忽略，小助手会记住你的偏好">
            ← 忽略
          </button>`;
      } else {
        badgeHtml = `
          <span class="tl-badge" style="background:rgba(${th.rgb},0.16);color:${th.hex};border:1px solid rgba(${th.rgb},0.35);">
            ${esc(ev.rightBadge?.text || "已确认")}
          </span>`;
      }

      const prepHtml = ev.prepReminder && !ev.prepReminder.dismissed ? `
        <div class="prep-strip">
          <span>✦ ${esc(ev.prepReminder.text)}</span>
          <button class="prep-ack" type="button" data-ack-reminder="${esc(ev.prepReminder.id)}" data-event-id="${esc(ev.eventId)}" aria-label="收起行前提醒">×</button>
        </div>
      ` : "";

      let connHtml = "";
      const conn = ev.connectorToNext;
      if (conn) {
        if (conn.style === "GAP_SUGGESTION") {
          connHtml = `<button class="conn-gap-btn" type="button" data-open-gap="${esc(ev.eventId)}">${esc(conn.label || "空档 3h+ · 附近补白 ✦")}</button>`;
        } else if (conn.style === "CONFLICT_DASHED") {
          connHtml = `
            <div class="conn-conflict">
              <span>⚡ ${esc(conn.label || "通勤紧张")}</span>
              <button class="conn-fix-btn" type="button" data-shift-after="${esc(ev.eventId)}">${esc(conn.quickFixAction?.buttonText || "顺延 30 分钟")}</button>
            </div>`;
        } else if (conn.style === "ALERT_PULSE") {
          connHtml = `
            <button class="conn-alert" type="button" data-open-planb="${esc(ev.eventId)}">
              <span class="conn-alert-label">🚨 ${esc(conn.label || "检测到突发预警")}</span>
              <span class="conn-alert-cta">备选方案</span>
            </button>`;
        } else {
          connHtml = `<div class="conn-solid"><span class="conn-solid-dot"></span><span>${esc(conn.label || "衔接充裕")}</span></div>`;
        }
      }

      listHtml += `
        <div class="tl-node">
          <span class="tl-dot" style="background:${th.hex};box-shadow:0 0 10px ${th.hex};"></span>
          <div class="tl-card ${isProposal ? "is-proposal" : "is-confirmed"} ${isHl ? "is-highlighted" : ""}"
            style="--card-rgb:${th.rgb};"
            data-open-l1="${esc(ev.eventId)}"
            ${ev.isDismissible ? `data-swipe-event="${esc(ev.eventId)}"` : ""}>
            <div class="tl-card-main">
              <div class="tl-card-top">
                <span class="tl-time" style="color:${th.hex};">${esc(ev.timeDisplay || "")}</span>
                <h4 class="tl-title">${esc(ev.title)}</h4>
              </div>
              <p class="tl-sub">${esc(ev.subtitle || "")}</p>
            </div>
            ${badgeHtml}
          </div>
          ${prepHtml}
          ${connHtml}
        </div>
      `;
    }
    listHtml += `</div>`;

    const anchors = tl.multiDayAnchors || [];
    const relayHtml = anchors.map((a) => `
      <button class="relay-bar" type="button" data-relay-date="${esc(a.targetDate || "")}" data-relay-event="${esc(a.targetEventId || "")}">
        <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
          <strong style="color:var(--sakura);">🌸 ${esc(a.targetDateDisplay || "跨日接力")}</strong> · ${esc(a.title)}
        </span>
        <span class="relay-cta">唤醒 ↗</span>
      </button>
    `).join("");

    vp.innerHTML = `
      ${archivedHtml}
      ${focusHtml}
      <div class="tl-section-head"><span>今日日程</span><span>左滑忽略 · 点击查看详情</span></div>
      ${listHtml}
      ${relayHtml}
    `;

    bindSwipeGestures();
  }

  /* ==========================================================================
     10. SWIPE-LEFT MIST DISSOLVE + NEGATIVE FEEDBACK LEARNING
     ========================================================================== */
  function bindSwipeGestures() {
    document.querySelectorAll("[data-swipe-event]").forEach((card) => {
      const eventId = card.dataset.swipeEvent;
      let startX = 0, dx = 0, active = false;

      card.addEventListener("pointerdown", (e) => {
        if (e.target.closest("button")) return;
        active = true;
        startX = e.clientX;
        dx = 0;
        card.setPointerCapture(e.pointerId);
        card.style.transition = "none";
      });

      card.addEventListener("pointermove", (e) => {
        if (!active) return;
        dx = Math.min(0, e.clientX - startX);
        if (Math.abs(dx) > 7) card.dataset.dragging = "1";
        const p = Math.min(1, Math.abs(dx) / 115);
        card.style.transform = `translateX(${dx}px) scale(${1 - p * 0.05})`;
        card.style.opacity = String(1 - p * 0.72);
        card.style.filter = `blur(${(p * 3.5).toFixed(1)}px)`;
      });

      const finish = () => {
        if (!active) return;
        active = false;
        if (dx < -72) {
          dismissEventWithMist(eventId, card);
        } else {
          card.style.transition = "transform .3s cubic-bezier(.22,1,.36,1), opacity .25s ease, filter .25s ease";
          card.style.transform = "";
          card.style.opacity = "";
          card.style.filter = "";
          setTimeout(() => { delete card.dataset.dragging; }, 60);
        }
      };

      card.addEventListener("pointerup", finish);
      card.addEventListener("pointercancel", finish);
    });
  }

  async function dismissEventWithMist(eventId, cardEl = null) {
    const tl = currentTimeline();
    const list = tl.timelineEvents || [];
    const idx = list.findIndex((e) => e.eventId === eventId);
    const removed = idx >= 0 ? list[idx] : (tl.nowFocusCard?.eventId === eventId ? tl.nowFocusCard : null);
    if (!removed) return;

    let normY = 0.45;
    if (cardEl) {
      const sr = $("phone-screen").getBoundingClientRect();
      const cr = cardEl.getBoundingClientRect();
      normY = Math.max(0.15, Math.min(0.85, (cr.top + cr.height / 2 - sr.top) / sr.height));
      cardEl.style.transition = "all .22s ease-out";
      cardEl.style.transform = "translateX(-140px) scale(0.88)";
      cardEl.style.opacity = "0";
      cardEl.style.filter = "blur(8px)";
    }
    burstPhoneFx("#C084FC", 0.45, normY, true);

    appState.lastDismissed = { date: appState.selectedDate, index: idx, card: removed };

    setTimeout(async () => {
      if (idx >= 0) list.splice(idx, 1);
      if (tl.nowFocusCard?.eventId === eventId) tl.nowFocusCard = list[0] || null;

      // Update adaptive negative-feedback learning stats LIVE
      const ls = appState.snapshot.learningStats;
      ls.totalDismissed = Number(ls.totalDismissed || 0) + 1;
      ls.suppressedPatternsCount = Number(ls.suppressedPatternsCount || 0) + 1;
      ls.precisionGainPct = +(Number(ls.precisionGainPct || 18.4) + 2.3).toFixed(1);
      ls.rules = [
        { pattern: `忽略闲聊 · ${removed.title.slice(0, 12)}`, kind: "keyword", weight: 0.89, hits: 1 },
        ...(ls.rules || []),
      ].slice(0, 5);

      renderPhoneHome();
      renderLearningBar();

      if (appState.dataMode === "live_account") {
        apiFetch(`/api/v1/events/${encodeURIComponent(eventId)}/dismiss`, {
          method: "POST",
          body: { reason: "USER_SWIPE_DISMISS" },
        }).catch(() => {});
      }

      showToast(`已忽略「${removed.title}」· 小助手已记住你的偏好`, "EXPLORE", {
        label: "撤销",
        onClick: () => undoDismiss(),
      });
    }, 210);
  }

  async function undoDismiss() {
    const rec = appState.lastDismissed;
    if (!rec) return;
    const tl = appState.snapshot.auraflow.timelinesByDate[rec.date];
    if (tl) {
      const insertAt = Math.max(0, Math.min(rec.index, tl.timelineEvents.length));
      tl.timelineEvents.splice(insertAt, 0, rec.card);
    }
    const ls = appState.snapshot.learningStats;
    ls.totalDismissed = Math.max(0, Number(ls.totalDismissed || 1) - 1);
    if (appState.dataMode === "live_account") {
      apiFetch(`/api/v1/events/${encodeURIComponent(rec.card.eventId)}/undo-dismiss`, { method: "POST", body: {} }).catch(() => {});
    }
    appState.lastDismissed = null;
    renderPhoneHome();
    renderLearningBar();
    showToast("已恢复该条日程建议", "TRAVEL");
  }

  /* ==========================================================================
     11. CONNECTOR ACTIONS (CONFLICT SHIFT, GAP POI DRAWER, PLAN-B DRAWER)
     ========================================================================== */
  function openDrawer(html) {
    $("phone-drawer-body").innerHTML = html;
    $("phone-drawer").classList.add("is-open");
    $("phone-drawer").setAttribute("aria-hidden", "false");
  }

  function closeDrawer() {
    $("phone-drawer").classList.remove("is-open");
    $("phone-drawer").setAttribute("aria-hidden", "true");
  }

  async function handleConflictShift(afterEventId) {
    const tl = currentTimeline();
    const list = tl.timelineEvents || [];
    const idx = list.findIndex((e) => e.eventId === afterEventId);
    if (idx < 0) return;
    const cur = list[idx];
    const next = list[idx + 1];

    if (appState.dataMode === "live_account" && cur.connectorToNext?.quickFixAction) {
      try {
        const updated = await apiFetch("/api/v1/home/actions/execute", {
          method: "POST",
          body: cur.connectorToNext.quickFixAction,
        });
        appState.snapshot.auraflow.timelinesByDate[updated.date || appState.selectedDate] = updated;
        renderPhoneHome();
        showToast("已为你顺延 30 分钟", "DINING");
        return;
      } catch (e) {
        showToast(e.message, "ALERT");
      }
    }

    cur.connectorToNext = { style: "NORMAL_SOLID", label: "已顺延 30m · 缓冲充裕" };
    if (next && /^\d{2}:\d{2}$/.test(next.timeDisplay || "")) {
      const [h, m] = next.timeDisplay.split(":").map(Number);
      const total = h * 60 + m + 30;
      next.timeDisplay = `${String(Math.floor(total / 60) % 24).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
    }
    burstPhoneFx("#FF914D", 0.5, 0.65);
    renderPhoneHome();
    showToast(`已将「${next?.title || "下一程"}」一键顺延 30 分钟，冲突消除`, "DINING");
  }

  function openGapDrawer(afterEventId) {
    const tl = currentTimeline();
    const ev = (tl.timelineEvents || []).find((e) => e.eventId === afterEventId);
    const spots = ev?.connectorToNext?.suggestions || ev?.connectorToNext?.gapSpots || [];
    openDrawer(`
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <div>
          <span class="kicker kicker-violet">空闲时光推荐</span>
          <h3 style="margin:2px 0 0;font-size:15px;color:var(--phone-ink);">🫧 发现 3h+ 空档 · 附近顺路推荐</h3>
        </div>
        <button class="icon-btn" type="button" data-close-drawer>✕</button>
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;">
        ${spots.map((sp, i) => `
          <button class="drawer-option" type="button" data-adopt-gap="${esc(afterEventId)}" data-spot-idx="${i}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
              <strong style="font-size:12.5px;">${esc(sp.title)}</strong>
              <span class="mono-num" style="font-size:10.5px;color:var(--violet);font-weight:700;">+ 插入 ${esc(sp.time || "")}</span>
            </div>
            <span style="font-size:11px;color:var(--phone-sub);">${esc(sp.detail || sp.subtitle || "")}</span>
          </button>
        `).join("")}
      </div>
    `);
  }

  async function adoptGapSpot(afterEventId, spotIdx) {
    const tl = currentTimeline();
    const list = tl.timelineEvents || [];
    const idx = list.findIndex((e) => e.eventId === afterEventId);
    if (idx < 0) return;
    const spot = list[idx].connectorToNext?.suggestions?.[spotIdx];
    if (!spot) return;

    if (appState.dataMode === "live_account") {
      try {
        const updated = await apiFetch("/api/v1/home/actions/execute", {
          method: "POST",
          body: {
            actionId: "ADOPT_GAP_SPOT",
            payload: { eventId: afterEventId, title: spot.title, time: spot.time, subtitle: spot.subtitle, durationMinutes: spot.durationMinutes },
          },
        });
        appState.snapshot.auraflow.timelinesByDate[updated.date || appState.selectedDate] = updated;
        closeDrawer();
        renderPhoneHome();
        showToast(`已插入补白日程「${spot.title}」`, "EXPLORE");
        return;
      } catch {
        // Fallback to optimistic update
      }
    }

    list[idx].connectorToNext = { style: "NORMAL_SOLID", label: "顺路衔接" };
    list.splice(idx + 1, 0, {
      eventId: `evt_gap_${Date.now()}`,
      timeDisplay: spot.time || "12:00",
      category: "EXPLORE",
      lifecycleStage: "CONFIRMED",
      themeToken: "EXPLORE_TEAL",
      title: spot.title,
      subtitle: spot.subtitle || spot.detail || "附近补白已嵌入",
      rightBadge: { type: "STATUS_TEXT", text: "补白已定" },
      isDismissible: false,
      connectorToNext: { style: "NORMAL_SOLID", label: "准时衔接下一程" },
    });
    closeDrawer();
    burstPhoneFx("#C084FC", 0.5, 0.45);
    renderPhoneHome();
    showToast(`已将「${spot.title}」嵌入今日 3.5h 空档`, "EXPLORE");
  }

  function findTimelineCard(tl, eventId) {
    if (!tl) return null;
    if (tl.nowFocusCard?.eventId === eventId) return tl.nowFocusCard;
    return (tl.timelineEvents || []).find((e) => e.eventId === eventId) || null;
  }

  function openPlanBDrawer(eventId) {
    const tl = currentTimeline();
    const ev = findTimelineCard(tl, eventId);
    const options = ev?.connectorToNext?.planBOptions || ev?.activeAlert?.planBOptions || [
      { id: "pb_indoor", actionId: "APPLY_PLAN_B", kind: "replace_indoor", title: "方案 A：替换为室内「浙江美术馆特展」", subtitle: "附近 480m 内高分室内场馆，全程不淋雨", payload: { eventId, choice: "replace_indoor" } },
      { id: "pb_shift",  actionId: "APPLY_PLAN_B", kind: "shift_time",     title: "方案 B：顺延后续晚宴 30 分钟并通知群聊", subtitle: "避开暴雨晚高峰，同步保留包厢座位", payload: { eventId, choice: "shift_dinner" } },
    ];
    openDrawer(`
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <div>
          <span class="kicker" style="color:var(--crimson);">雨天备选方案</span>
          <h3 style="margin:2px 0 0;font-size:15px;color:var(--phone-ink);">☂️ 检测到降雨与出行提醒</h3>
        </div>
        <button class="icon-btn" type="button" data-close-drawer>✕</button>
      </div>
      <p style="margin:0;font-size:11.5px;color:var(--phone-sub);">小助手已为你提前备好雨天替代方案，点击即可一键替换：</p>
      <div style="display:flex;flex-direction:column;gap:8px;">
        ${options.map((opt, i) => `
          <button class="drawer-option ${i === 0 ? "drawer-option-alert" : ""}" type="button" data-apply-planb="${esc(eventId)}" data-planb-idx="${i}">
            <strong style="font-size:12.5px;">${esc(opt.title)}</strong>
            <span style="font-size:11px;color:var(--phone-sub);">${esc(opt.subtitle || "")}</span>
          </button>
        `).join("")}
      </div>
    `);
  }

  async function applyPlanB(eventId, idx) {
    const tl = currentTimeline();
    const ev = findTimelineCard(tl, eventId);
    const opt = (ev?.connectorToNext?.planBOptions || ev?.activeAlert?.planBOptions || [])[idx];

    if (appState.dataMode === "live_account" && opt?.payload) {
      try {
        const updated = await apiFetch("/api/v1/home/actions/execute", {
          method: "POST",
          body: { actionId: opt.actionId || "APPLY_PLAN_B", payload: opt.payload },
        });
        appState.snapshot.auraflow.timelinesByDate[updated.date || appState.selectedDate] = updated;
        appState.snapshot.auraflow.mascotState = "LISTENING";
        closeDrawer();
        renderAll();
        showToast("已切换为雨天备选方案", "SHOPPING");
        return;
      } catch {
        // Fallback to local state transition
      }
    }

    if (ev) {
      ev.connectorToNext = {
        style: "NORMAL_SOLID",
        label: opt?.kind === "replace_indoor"
          ? "已切换室内备选 · 浙江美术馆"
          : "已顺延晚宴并同步通知群聊",
      };
      ev.activeAlert = null;
    }
    const stateStage = appState.snapshot.agentTopology.pipelineStages.find((s) => s.id === "state");
    if (stateStage) {
      stateStage.status = "done";
      stateStage.detail = "已确认雨天备选方案，行程已更新为最新安排。";
    }
    appState.snapshot.auraflow.mascotState = "LISTENING";
    closeDrawer();
    burstPhoneFx("#00E676", 0.5, 0.5);
    renderTopology();
    renderPhoneHome();
    showToast(`已切换为「${opt?.title || "雨天备选方案"}」`, "SHOPPING");
  }

  /* ==========================================================================
     12. SLIDE-OVER L1 3D HOLOGRAPHIC DETAIL SHEET
     ========================================================================== */
  async function openL1(eventId) {
    appState.activeL1EventId = eventId;
    appState.l1ForceSandpit = false;

    let detail = appState.snapshot.auraflow.detailsByEventId[eventId] || appState.l1DetailCache[eventId];
    if (!detail && appState.dataMode === "live_account") {
      try {
        detail = await apiFetch(`/api/v1/events/${encodeURIComponent(eventId)}/detail`);
        appState.l1DetailCache[eventId] = detail;
      } catch {
        detail = null;
      }
    }
    if (!detail) {
      const tl = currentTimeline();
      const card = (tl.timelineEvents || []).find((e) => e.eventId === eventId) || tl.nowFocusCard;
      detail = {
        eventId,
        category: card?.category || "OFFICE",
        lifecycleStage: card?.lifecycleStage || "CONFIRMED",
        themeToken: card?.themeToken || "TRAVEL_CYAN",
        header: { title: card?.title || "日程详情", subtitle: card?.subtitle || "", badgeText: card?.rightBadge?.text || "已确认" },
        detailBlocks: [
          { blockType: "SUMMARY_KV_CARD", data: { title: card?.title || "事项概览", summary: card?.subtitle || "", entries: [{ label: "时间", value: card?.timeDisplay || "待定" }, { label: "状态", value: card?.lifecycleStage === "CONFIRMED" ? "已确认" : "待确认" }] } },
        ],
        deepLinks: [{ type: "CALENDAR_INSERT", label: "导出系统日历 ICS", uri: `#ics:${eventId}` }],
      };
      appState.snapshot.auraflow.detailsByEventId[eventId] = detail;
    }

    setHighlight({ eventId });
    $("phone-l1").classList.add("is-open");
    $("phone-l1").setAttribute("aria-hidden", "false");
    renderL1(detail);
  }

  function closeL1() {
    appState.activeL1EventId = null;
    $("phone-l1").classList.remove("is-open");
    $("phone-l1").setAttribute("aria-hidden", "true");
  }

  function renderL1(detail) {
    const th = catTheme(detail.category, detail.themeToken);
    const stageText = detail.lifecycleStage === "CONFIRMED" ? "已确认" : "待确认";
    $("l1-kicker").textContent = `${th.label} · ${stageText}`;
    $("l1-kicker").style.color = th.hex;

    const blocks = detail.detailBlocks || [];
    const hasHolo = blocks.some((b) => b.blockType === "HOLO_3D_PASS_CARD");
    const hasSandpit = blocks.some((b) => ["MAP_TRAVEL_TRAJECTORY", "MAP_DINING_ISOCHRONE", "PLAN_DECK_CAROUSEL"].includes(b.blockType));
    const showHoloOnly = detail.lifecycleStage === "CONFIRMED" && hasHolo && !appState.l1ForceSandpit;

    const toggleBtn = $("l1-toggle-view");
    if (detail.lifecycleStage === "CONFIRMED" && hasHolo && hasSandpit) {
      toggleBtn.hidden = false;
      toggleBtn.textContent = showHoloOnly ? "方案对比" : "电子凭证";
    } else {
      toggleBtn.hidden = true;
    }

    const selectedPlanId = detail.stateBindings?.selectedPlanId;
    let html = `
      <div>
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
          <h3 style="margin:0;font-size:16.5px;color:var(--phone-ink);line-height:1.25;">${esc(detail.header?.title || "")}</h3>
          <span class="tl-badge" style="background:rgba(${th.rgb},0.16);color:${th.hex};border:1.5px solid rgba(${th.rgb},0.4);">${esc(stageText)}</span>
        </div>
        <p style="margin:4px 0 0;font-size:11.5px;color:var(--phone-sub);">${esc(detail.header?.subtitle || "")}</p>
      </div>
    `;

    for (const block of blocks) {
      if (block.blockType === "ENTITY_CHIP_BAR") {
        html += `<div class="chip-row">${(block.data.entities || []).map((e) => `<span class="pii-type-chip">${esc(e.label)}</span>`).join("")}</div>`;
      } else if (block.blockType === "HOLO_3D_PASS_CARD" && showHoloOnly) {
        html += renderHoloCardHtml(block.data, th);
      } else if (!showHoloOnly && block.blockType === "MAP_TRAVEL_TRAJECTORY") {
        html += renderTravelSvgMap(block.data);
      } else if (!showHoloOnly && block.blockType === "MAP_DINING_ISOCHRONE") {
        html += renderDiningIsochroneSvg(block.data, selectedPlanId);
      } else if (!showHoloOnly && block.blockType === "PLAN_DECK_CAROUSEL") {
        html += `
          <div class="l1-plans-row">
            ${(block.data.plans || []).map((p) => `
              <button class="l1-plan-card ${p.planId === selectedPlanId ? "is-selected" : ""}" type="button" data-select-plan="${esc(p.planId)}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
                  <strong style="font-size:12px;">${esc(p.title)}</strong>
                  <span class="mono-num" style="font-size:10px;font-weight:800;color:${th.hex};">${esc(p.scoreRing?.value ?? 95)}%</span>
                </div>
                <div style="font-size:10px;color:var(--phone-sub);margin-top:3px;">${esc(p.subtitle || "")}</div>
                <div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:7px;">
                  <strong class="mono-num" style="font-size:14px;color:var(--phone-ink);">${esc(p.priceText || "")}</strong>
                  <span style="font-size:10px;font-weight:700;color:${th.hex};">${p.isRecommended ? "🌸 AI 推荐" : "候选"}</span>
                </div>
              </button>
            `).join("")}
          </div>`;
      } else if (block.blockType === "CHART_PRICE_TREND") {
        html += renderPriceSparkline(block.data);
      } else if (block.blockType === "INTERACTIVE_CHECKLIST") {
        html += `
          <div style="display:flex;flex-direction:column;gap:6px;">
            <span class="subhead">${esc(block.data.title || "事项清单")}</span>
            ${(block.data.items || []).map((it) => `
              <button class="check-row ${it.checked ? "is-done" : ""}" type="button" data-toggle-check="${esc(it.itemId)}">
                <span>${it.checked ? "☑" : "☐"} ${esc(it.label)}</span>
                <span style="font-size:10px;color:var(--phone-sub);">${esc(it.subText || "")}</span>
              </button>
            `).join("")}
          </div>`;
      } else if (block.blockType === "SCHEDULE_OVERVIEW") {
        const d = block.data || {};
        const entries = [
          d.origin && d.destination ? { label: "路线", value: `${d.origin} → ${d.destination}` } : null,
          d.service ? { label: "班次", value: [d.service, d.seat, d.gate ? `检票口 ${d.gate}` : ""].filter(Boolean).join(" · ") } : null,
          d.place ? { label: "地点", value: d.place } : null,
          d.address ? { label: "地址", value: d.address } : null,
          d.workTitle ? { label: "归属工作区", value: d.workTitle } : null,
        ].filter(Boolean);
        html += `
          <div style="padding:11px;border-radius:17px;background:var(--phone-card);border:1.5px solid var(--phone-card-border);display:flex;flex-direction:column;gap:6px;">
            <strong style="font-size:12.5px;color:var(--phone-ink);">✨ 行程结构化概览</strong>
            ${entries.map((e) => `<div style="display:flex;justify-content:space-between;gap:8px;font-size:11px;border-top:1px solid var(--phone-card-border);padding-top:5px;"><span style="color:var(--phone-sub);">${esc(e.label)}</span><strong style="color:var(--phone-ink);text-align:right;">${esc(e.value)}</strong></div>`).join("")}
            ${(d.notes || d.preparations || []).length ? `<div class="chip-row" style="margin-top:4px;">${(d.notes || d.preparations).map((n) => `<span class="pii-type-chip">🌸 ${esc(n)}</span>`).join("")}</div>` : ""}
          </div>`;
      } else if (block.blockType === "SUMMARY_KV_CARD") {
        html += `
          <div style="padding:11px;border-radius:17px;background:var(--phone-card);border:1.5px solid var(--phone-card-border);display:flex;flex-direction:column;gap:6px;">
            <strong style="font-size:12.5px;color:var(--phone-ink);">${esc(block.data.title || "")}</strong>
            <p style="margin:0;font-size:11px;color:var(--phone-sub);">${esc(block.data.summary || "")}</p>
            ${(block.data.entries || []).map((e) => `<div style="display:flex;justify-content:space-between;font-size:11px;border-top:1px solid var(--phone-card-border);padding-top:5px;"><span style="color:var(--phone-sub);">${esc(e.label)}</span><strong style="color:var(--phone-ink);">${esc(e.value)}</strong></div>`).join("")}
          </div>`;
      }
    }

    // Slide to confirm bar for PROPOSAL
    if (detail.lifecycleStage === "PROPOSAL" && detail.stickyDock?.dockType === "SLIDE_CONFIRM_BAR") {
      html += `
        <div style="display:flex;flex-direction:column;gap:6px;">
          <div id="l1-slide-track" class="slide-track">
            <div id="l1-slide-fill" class="slide-fill"></div>
            <div id="l1-slide-label" class="slide-label">${esc(detail.stickyDock.label || "滑动一键确认方案")}</div>
            <div id="l1-slide-knob" class="slide-knob">→</div>
          </div>
          <button class="link-btn" type="button" data-quick-confirm style="align-self:center;font-size:10.5px;">或点击此处一键完成确认</button>
        </div>
      `;
    }

    // DeepLink Buttons (top-level deepLinks + DEEP_LINK_ACTIONS detail block)
    const blockLinks = blocks
      .filter((b) => b.blockType === "DEEP_LINK_ACTIONS")
      .flatMap((b) => b.data?.links || b.data?.deepLinks || b.data?.actions || []);
    const seenLink = new Set();
    const links = [...(detail.deepLinks || []), ...blockLinks].filter((lk) => {
      const k = `${lk.type || ""}:${lk.label || ""}`;
      if (!lk.label || seenLink.has(k)) return false;
      seenLink.add(k);
      return true;
    });
    if (links.length) {
      html += `
        <div class="deeplink-row">
          ${links.map((lk) => {
            if (lk.type === "CALENDAR_INSERT" || (lk.uri || "").startsWith("#ics:")) {
              return `<button class="deeplink-btn" type="button" data-export-ics="${esc(detail.eventId)}">📅 ${esc(lk.label)}</button>`;
            }
            const href = lk.fallbackUrl || lk.uri || "#";
            const safeHref = /^https?:\/\//.test(href) ? href : "#";
            return `<a class="deeplink-btn" href="${esc(safeHref)}" target="_blank" rel="noopener noreferrer">↗ ${esc(lk.label)}</a>`;
          }).join("")}
        </div>
      `;
    }

    $("l1-body").innerHTML = html;
    bindHoloTilt();
    bindSlideConfirm();
  }

  function renderHoloCardHtml(data, th) {
    const bars = Array.from({ length: 28 }, (_, i) =>
      `<span style="flex:${i % 4 === 0 ? 2 : 1};background:${i % 7 === 0 ? "#FFE4EE" : "#FFFFFF"};opacity:.88;border-radius:2px;"></span>`
    ).join("");
    const bg = isNightTheme()
      ? "linear-gradient(135deg,#4f1d3f,#33183c 52%,#5c1f43)"
      : "linear-gradient(135deg,#e44c88,#a855f7 56%,#f472b6)";
    return `
      <div class="holo-stage">
        <div id="holo-3d-card" class="holo-card" style="background:${bg};">
          <div class="holo-foil"></div>
          <div style="position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:10.5px;font-weight:800;color:#fff;">🌸 ${esc(String(data.issuer || "微光电子凭证").replace(/ScreenMind\s*PartyAgent/gi, "微光小助手"))}</span>
            <span class="mono-num" style="font-size:9.5px;padding:2px 8px;border-radius:999px;background:rgba(255,255,255,.22);color:#fff;">${esc(data.statusChip === "CONFIRMED" ? "已确认" : data.statusChip === "RESERVED" ? "已订座" : (data.statusChip || "已确认"))}</span>
          </div>
          <div class="holo-codes" style="position:relative;z-index:2;">
            <div>
              <div class="holo-airport">${esc(data.heroLeft?.primary || "")}</div>
              <div style="font-size:10px;color:#ffe4f0;">${esc(data.heroLeft?.secondary || "")}</div>
              <div class="mono-num" style="font-size:11px;color:#fff;font-weight:700;">${esc(data.heroLeft?.time || "")}</div>
            </div>
            <div style="flex:1;height:2px;background:linear-gradient(90deg,#fff,#ffd1e3);margin:0 8px;border-radius:99px;"></div>
            <div style="text-align:right;">
              <div class="holo-airport">${esc(data.heroRight?.primary || "")}</div>
              <div style="font-size:10px;color:#ffe4f0;">${esc(data.heroRight?.secondary || "")}</div>
              <div class="mono-num" style="font-size:11px;color:#fff;font-weight:700;">${esc(data.heroRight?.time || "")}</div>
            </div>
          </div>
          <div class="holo-divider" style="position:relative;z-index:2;"></div>
          <div class="holo-grid" style="position:relative;z-index:2;">
            ${(data.metaGrid || []).map((m) => `<div><small>${esc(m.label)}</small><strong>${esc(m.value)}</strong></div>`).join("")}
          </div>
          <div style="position:relative;z-index:2;margin-top:12px;height:20px;display:flex;gap:2px;">${bars}</div>
        </div>
      </div>
    `;
  }

  function renderTravelSvgMap(data) {
    const orig = data.origin?.name || "上海虹桥";
    const dest = data.destination?.name || "杭州东站";
    const night = isNightTheme();
    const grid = night ? "rgba(255,133,179,0.14)" : "rgba(236,102,152,0.14)";
    const ink = night ? "#FFF1F6" : "#3D1D2C";
    const sky = night ? "#6ECAFF" : "#1582CC";
    return `
      <div class="l1-map-box">
        <div class="l1-map-head"><span>🚄 长三角城际轨迹沙盘</span><span class="mono-num" style="color:${sky};">${esc(data.origin?.code || "SHA")} → ${esc(data.destination?.code || "HGH")}</span></div>
        <svg viewBox="0 0 320 132" style="width:100%;height:132px;display:block;">
          <g stroke="${grid}" stroke-width="0.8">
            <line x1="0" y1="33" x2="320" y2="33"/><line x1="0" y1="66" x2="320" y2="66"/><line x1="0" y1="99" x2="320" y2="99"/>
            <line x1="64" y1="0" x2="64" y2="132"/><line x1="160" y1="0" x2="160" y2="132"/><line x1="256" y1="0" x2="256" y2="132"/>
          </g>
          <path d="M 52 94 Q 160 20 268 78" fill="none" stroke="${sky}" stroke-width="2.8" class="topo-flow-path"/>
          <path d="M 52 94 Q 160 110 268 78" fill="none" stroke="#FF6B9D" stroke-width="1.8" stroke-dasharray="4 4" opacity="0.72"/>
          <circle cx="52" cy="94" r="9" fill="rgba(77,184,255,0.22)"/>
          <circle cx="52" cy="94" r="4.8" fill="${sky}"/>
          <text x="52" y="114" text-anchor="middle" fill="${ink}" font-size="10" font-weight="800">${esc(orig)}</text>
          <circle cx="268" cy="78" r="9" fill="rgba(255,107,157,0.22)"/>
          <circle cx="268" cy="78" r="4.8" fill="#FF6B9D"/>
          <text x="268" y="99" text-anchor="middle" fill="${ink}" font-size="10" font-weight="800">${esc(dest)}</text>
          <text x="160" y="34" text-anchor="middle" fill="${sky}" font-size="9.5" font-weight="700" font-family="ui-monospace, monospace">复兴号高铁直达 · 准点 99%</text>
        </svg>
      </div>
    `;
  }

  function renderDiningIsochroneSvg(data, selectedPlanId) {
    const venues = data.venues || [];
    const parts = data.participants || [];
    const active = venues.find((v) => v.linkedPlanId === selectedPlanId) || venues[0] || { x: 165, y: 84, name: "西湖重心", avgTransitMinutes: 21, commuteByParticipant: {} };
    const night = isNightTheme();
    const ink = night ? "#FFF1F6" : "#3D1D2C";
    const sub = night ? "#FFA47A" : "#C44D1E";
    const nodeFill = night ? "#351C36" : "#FFFFFF";
    const nodeStroke = night ? "#FF85B3" : "#F29EC0";

    // Auto-project lat/lng to 320x165 SVG coordinates when explicit pixel x/y are omitted
    const allPts = [...parts, ...venues].filter((p) => typeof p.lat === "number" && typeof p.lng === "number");
    const needProj = typeof active.x !== "number" && allPts.length > 0;
    const minLng = needProj ? Math.min(...allPts.map((p) => p.lng)) : 0;
    const maxLng = needProj ? Math.max(...allPts.map((p) => p.lng)) : 1;
    const minLat = needProj ? Math.min(...allPts.map((p) => p.lat)) : 0;
    const maxLat = needProj ? Math.max(...allPts.map((p) => p.lat)) : 1;
    const proj = (pt, fallbackX, fallbackY) => {
      if (typeof pt.x === "number" && typeof pt.y === "number") return [pt.x, pt.y];
      if (!needProj || typeof pt.lat !== "number" || typeof pt.lng !== "number") return [fallbackX, fallbackY];
      const nx = maxLng === minLng ? 0.5 : (pt.lng - minLng) / (maxLng - minLng);
      const ny = maxLat === minLat ? 0.5 : (maxLat - pt.lat) / (maxLat - minLat);
      return [48 + nx * 224, 34 + ny * 98];
    };
    const [vx, vy] = proj(active, 165, 84);
    return `
      <div class="l1-map-box">
        <div class="l1-map-head"><span>🍡 多人等时圈重心图 (15/30/45m)</span><span class="mono-num" style="color:${sub};">平均 ${esc(active.avgTransitMinutes || 21)}m</span></div>
        <svg viewBox="0 0 320 165" style="width:100%;height:165px;display:block;">
          <g transform="translate(${vx.toFixed(1)},${vy.toFixed(1)})">
            <circle r="66" fill="rgba(255,138,91,0.1)" stroke="rgba(255,138,91,0.32)" stroke-dasharray="3 4"/>
            <circle r="44" fill="none" stroke="rgba(255,138,91,0.48)"/>
            <circle r="22" fill="none" stroke="rgba(255,107,157,0.68)"/>
          </g>
          ${parts.map((p, idx) => {
            const [px, py] = proj(p, 50 + idx * 72, 40 + (idx % 2) * 85);
            const mins = active.commuteByParticipant?.[p.id] ?? 20;
            return `
              <line x1="${px.toFixed(1)}" y1="${py.toFixed(1)}" x2="${vx.toFixed(1)}" y2="${vy.toFixed(1)}" stroke="#FF8A5B" stroke-width="1.8" class="topo-flow-path" opacity="0.82"/>
              <circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="10" fill="${nodeFill}" stroke="${nodeStroke}" stroke-width="1.6"/>
              <text x="${px.toFixed(1)}" y="${(py + 3.2).toFixed(1)}" text-anchor="middle" fill="${ink}" font-size="8.5" font-weight="800">${esc(p.avatarTag || "友")}</text>
              <text x="${((px + vx) / 2).toFixed(1)}" y="${((py + vy) / 2 - 4).toFixed(1)}" text-anchor="middle" fill="${sub}" font-size="8.5" font-weight="700" font-family="ui-monospace, monospace">${esc(mins)}m</text>
            `;
          }).join("")}
          <circle cx="${vx.toFixed(1)}" cy="${vy.toFixed(1)}" r="7" fill="#FF6B9D" stroke="#FFFFFF" stroke-width="2"/>
          <text x="${vx.toFixed(1)}" y="${(vy - 12).toFixed(1)}" text-anchor="middle" fill="${ink}" font-size="10" font-weight="800">${esc((active.name || "").split("·")[0])}</text>
        </svg>
      </div>
    `;
  }

  function renderPriceSparkline(data) {
    const series = data.series || [];
    if (!series.length) return "";
    const vals = series.map((s) => Number(s.price || 0));
    const min = Math.min(...vals) - 20;
    const max = Math.max(...vals) + 20;
    const pts = series.map((s, i) => ({
      ...s,
      x: 24 + (i * 272) / Math.max(1, series.length - 1),
      y: 76 - ((s.price - min) / Math.max(1, max - min)) * 52,
    }));
    const d = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
    const night = isNightTheme();
    const mint = night ? "#4EE3A7" : "#138A5A";
    const sub = night ? "#D9B2C5" : "#7D4D63";
    return `
      <div class="l1-map-box">
        <div class="l1-map-head"><span>📉 ${esc(data.itemName || "历史比价走势")}</span><span class="mono-num" style="color:${mint};">今日 ¥${esc(series[series.length - 1].price)}</span></div>
        <svg viewBox="0 0 320 96" style="width:100%;height:96px;display:block;">
          <path d="${d}" fill="none" stroke="${mint}" stroke-width="2.6" stroke-linecap="round"/>
          ${pts.map((p) => `
            <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="#FFFFFF" stroke="${mint}" stroke-width="2"/>
            <text x="${p.x.toFixed(1)}" y="91" text-anchor="middle" fill="${sub}" font-size="8.5" font-weight="600" font-family="ui-monospace, monospace">${esc(p.date)}</text>
          `).join("")}
        </svg>
      </div>
    `;
  }

  function bindHoloTilt() {
    const card = $("holo-3d-card");
    if (!card) return;
    const move = (cx, cy) => {
      const r = card.getBoundingClientRect();
      const x = (cx - r.left) / r.width;
      const y = (cy - r.top) / r.height;
      card.style.transform = `rotateX(${((0.5 - y) * 16).toFixed(2)}deg) rotateY(${((x - 0.5) * 18).toFixed(2)}deg)`;
      card.style.setProperty("--gx", `${(x * 100).toFixed(1)}%`);
      card.style.setProperty("--gy", `${(y * 100).toFixed(1)}%`);
    };
    const reset = () => {
      card.style.transform = "";
      card.style.setProperty("--gx", "50%");
      card.style.setProperty("--gy", "50%");
    };
    card.addEventListener("mousemove", (e) => move(e.clientX, e.clientY));
    card.addEventListener("mouseleave", reset);
  }

  function bindSlideConfirm() {
    const track = $("l1-slide-track");
    const knob = $("l1-slide-knob");
    const fill = $("l1-slide-fill");
    const label = $("l1-slide-label");
    if (!track || !knob) return;

    let dragging = false, startX = 0, curX = 0, maxX = 0;
    knob.addEventListener("pointerdown", (e) => {
      dragging = true;
      knob.setPointerCapture(e.pointerId);
      maxX = track.clientWidth - knob.clientWidth - 10;
      startX = e.clientX - curX;
      knob.style.transition = "none";
      fill.style.transition = "none";
    });
    knob.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      curX = Math.max(0, Math.min(maxX, e.clientX - startX));
      knob.style.transform = `translateX(${curX}px)`;
      fill.style.width = `${curX + knob.clientWidth + 4}px`;
      label.style.opacity = String(Math.max(0.1, 1 - curX / (maxX * 0.8)));
      if (curX >= maxX * 0.86) {
        dragging = false;
        confirmActiveL1();
      }
    });
    const reset = () => {
      if (!dragging) return;
      dragging = false;
      curX = 0;
      knob.style.transition = "transform .3s cubic-bezier(.22,1,.36,1)";
      fill.style.transition = "width .3s cubic-bezier(.22,1,.36,1)";
      knob.style.transform = "";
      fill.style.width = "42px";
      label.style.opacity = "1";
    };
    knob.addEventListener("pointerup", reset);
    knob.addEventListener("pointercancel", reset);
  }

  async function confirmActiveL1() {
    const eid = appState.activeL1EventId;
    if (!eid) return;
    const detail = appState.snapshot.auraflow.detailsByEventId[eid];
    if (!detail || detail.lifecycleStage === "CONFIRMED") return;

    if (appState.dataMode === "live_account" && detail.stickyDock?.actionId) {
      try {
        const res = await apiFetch(`/api/v1/events/${encodeURIComponent(eid)}/confirm`, {
          method: "POST",
          body: {
            actionId: detail.stickyDock.actionId,
            selectedPlanId: detail.stateBindings?.selectedPlanId || null,
            idempotencyKey: `studio_${eid}_${Date.now()}`,
          },
        });
        appState.snapshot.auraflow.detailsByEventId[eid] = res;
        renderL1(res);
        await loadLiveOverview();
        burstPhoneFx("#00E5FF", 0.5, 0.55);
        showToast("已确认方案并生成电子凭证", detail.category);
        return;
      } catch (e) {
        showToast(e.message, "ALERT");
      }
    }

    detail.lifecycleStage = "CONFIRMED";
    detail.header.badgeText = "已确认";
    const tl = currentTimeline();
    const updateCard = (c) => {
      if (!c || c.eventId !== eid) return;
      c.lifecycleStage = "CONFIRMED";
      c.isDismissible = false;
      c.rightBadge = { type: "STATUS_TEXT", text: c.category === "TRAVEL" ? "已出票" : "已订座" };
    };
    updateCard(tl.nowFocusCard);
    (tl.timelineEvents || []).forEach(updateCard);

    burstPhoneFx(catTheme(detail.category).hex, 0.5, 0.55);
    appState.l1ForceSandpit = false;
    renderL1(detail);
    renderPhoneHome();
    showToast(`已确认「${detail.header.title}」，电子凭证已就绪`, detail.category);
  }

  function exportEventIcs(eventId) {
    const detail = appState.snapshot.auraflow.detailsByEventId[eventId];
    const title = detail?.header?.title || "ScreenMind 日程";
    const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
    const ics = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//ScreenMind AuraFlow//CN",
      "BEGIN:VEVENT",
      `UID:${eventId}@screenmind.local`,
      `DTSTAMP:${stamp}`,
      `SUMMARY:${title}`,
      `DESCRIPTION:${detail?.header?.subtitle || "ScreenMind 微光小助手整理"}`,
      "END:VEVENT",
      "END:VCALENDAR",
    ].join("\r\n");
    const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${eventId}.ics`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`已导出「${title}」标准日历文件 (.ics)`, "TRAVEL");
  }

  /* ==========================================================================
     13. INTERACTIVE DEFENSE TRIGGERS (END-TO-END CAUSALITY DEMOS)
     ========================================================================== */
  function triggerSmsAutoTicket() {
    appState.dayModeOverride = null;
    appState.selectedDate = appState.snapshot.auraflow.availableDates[0]?.date || appState.selectedDate;
    appState.snapshot.auraflow.mascotState = "THINKING";
    renderMascot();
    showToast("收到 12306 出票短信 · 正在本机自动隐藏手机号与取票码…", "TRAVEL");

    setTimeout(() => {
      const ps = appState.snapshot.privacyShield;
      ps.totalPiiMasked = Number(ps.totalPiiMasked || 0) + 2;
      if ("verification_code" in ps.countsByType) {
        ps.countsByType.verification_code = Number(ps.countsByType.verification_code || 0) + 1;
      } else {
        ps.countsByType.verifyCode = Number(ps.countsByType.verifyCode || 0) + 1;
      }
      ps.countsByType.phone = Number(ps.countsByType.phone || 0) + 1;
      ps.recentClues.unshift({
        id: `clue_sms_${Date.now()}`,
        appName: "短信 · 铁路 12306",
        chatTitle: "出票通知",
        speaker: "12306",
        side: "left",
        capturedAt: "刚刚",
        dedupPct: 82,
        redactedText: "【铁路12306】您已成功购得 G7305 次 14:20 上海虹桥—杭州东 04车08F，检票口 12A，联系手机 [手机号已脱敏]，取票验证码 [验证码已脱敏]。",
        redactions: [{ type: "phone", label: "[手机号已脱敏]" }, { type: "verifyCode", label: "[验证码已脱敏]" }],
        sourceRef: "scr_sms_g7305:blk_01",
      });

      const tl = currentTimeline();
      const targetCard = [tl.nowFocusCard, ...(tl.timelineEvents || [])]
        .find((c) => c && c.category === "TRAVEL" && c.lifecycleStage === "PROPOSAL")
        || [tl.nowFocusCard, ...(tl.timelineEvents || [])].find((c) => c && c.category === "TRAVEL");
      const targetId = targetCard?.eventId || "evt_sh_g7305";
      const morph = (c) => {
        if (!c || c.eventId !== targetId) return;
        c.lifecycleStage = "CONFIRMED";
        c.isDismissible = false;
        c.subtitle = "04车 08F 靠窗 · 检票口 12A · 已自动更新出票";
        c.rightBadge = { type: "STATUS_TEXT", text: "已出票" };
      };
      morph(tl.nowFocusCard);
      (tl.timelineEvents || []).forEach(morph);
      const det = appState.snapshot.auraflow.detailsByEventId[targetId];
      if (det) {
        det.lifecycleStage = "CONFIRMED";
        det.header.badgeText = "已出票";
      }

      appState.snapshot.auraflow.mascotState = "LISTENING";
      burstPhoneFx("#00E5FF", 0.5, 0.38);
      renderAll();
      setHighlight({ eventId: targetId, sourceRef: "scr_sms_g7305:blk_01" });
      showToast("出票信息已自动同步！点击手机里的车次卡片即可查看电子客票", "TRAVEL");
    }, 650);
  }

  function triggerEmergencyAlert() {
    appState.dayModeOverride = null;
    appState.selectedDate = appState.snapshot.auraflow.availableDates[0]?.date || appState.selectedDate;
    const tl = currentTimeline();
    const first = (tl.timelineEvents || []).find((e) => e.category === "TRAVEL") || tl.timelineEvents?.[0];
    if (first) {
      first.connectorToNext = {
        style: "ALERT_PULSE",
        label: "杭州降雨提醒 · 西湖户外漫步受影响，点击查看室内备选",
        severity: "HIGH",
        planBOptions: [
          { id: "pb_indoor", actionId: "APPLY_PLAN_B", kind: "replace_indoor", title: "方案 A：替换为室内「浙江美术馆特展」", subtitle: "距西湖 480m · 附近高分室内场馆", payload: { eventId: first.eventId, choice: "replace_indoor" } },
          { id: "pb_shift",  actionId: "APPLY_PLAN_B", kind: "shift_time",     title: "方案 B：顺延晚宴至 19:00 并通知群聊", subtitle: "避开晚高峰降雨，同步保留桂影 03 包厢", payload: { eventId: first.eventId, choice: "shift_dinner" } },
        ],
      };
    }
    const st = appState.snapshot.agentTopology.pipelineStages.find((s) => s.id === "state");
    if (st) st.status = "alert";
    appState.snapshot.auraflow.mascotState = "ALERTING";
    renderAll();
    showToast("已收到杭州降雨提醒 · 点击手机里的「备选方案」一键换室内", "ALERT");
  }

  function triggerJokeMisjudgment() {
    appState.dayModeOverride = null;
    const tl = currentTimeline();
    tl.timelineEvents = (tl.timelineEvents || []).filter((e) => e.eventId !== "evt_joke_paris");
    tl.timelineEvents.unshift({
      eventId: "evt_joke_paris",
      timeDisplay: "明日 09:00",
      category: "EXPLORE",
      lifecycleStage: "PROPOSAL",
      themeToken: "EXPLORE_TEAL",
      title: "上海 → 巴黎 · 喝咖啡（疑似玩笑）",
      subtitle: "← 左滑忽略卡片 · 小助手会记住你的偏好",
      rightBadge: { type: "CTA_PILL", text: "待确认" },
      isDismissible: true,
      connectorToNext: { style: "NORMAL_SOLID", label: "不确定是否为真实计划" },
    });
    appState.snapshot.privacyShield.recentClues.unshift({
      id: "clue_joke_paris",
      appName: "微信 · 周末吹水群",
      chatTitle: "周末吹水群",
      speaker: "阿泽",
      side: "left",
      capturedAt: "刚刚",
      dedupPct: 58,
      redactedText: "走！明天早上九点打飞的去巴黎左岸喝杯浓缩咖啡哈哈哈哈😂",
      redactions: [],
      sourceRef: "scr_joke:blk_01",
    });
    renderPrivacyPane();
    renderPhoneHome();
    showToast("已识别到一条疑似玩笑聊天 · 在右侧手机向左滑动即可忽略并记住偏好", "EXPLORE");
  }

  /* ==========================================================================
     14. RENDER EFFECTS COMPARISON & LIGHTWEIGHT RUNTIME CHARTS (BESPOKE SVG)
     ========================================================================== */
  function renderBenchmark() {
    const bm = appState.snapshot.benchmark || {};
    const m = bm.metrics || {};
    const models = m.models || [];
    const sm = models.find((x) => /screenmind|樱灵/i.test(x.name)) || models[models.length - 1] || {};
    const raw = models[0] || {};
    const hub = appState.snapshot.serverTelemetry?.hubMetrics || {};

    // Bottom Strip in Command View
    $("strip-metrics").innerHTML = `
      <span class="strip-kpi">🌸 安排清晰准确 <strong class="accent-sakura">${esc(sm.taskAccuracyPct ?? 96)}%</strong></span>
      <span class="strip-kpi">响应快速 <strong class="accent-amber">${esc(sm.e2eLatencyS ?? 4.8)}s</strong></span>
      <span class="strip-kpi">隐私仅留本机 <strong class="accent-emerald">0 原图上传</strong></span>
    `;

    $("bench-source-pill").textContent = "6 大真实场景实测";

    // 5 KPI Tiles
    const tiles = [
      { label: "复杂场景完整率", value: `${sm.taskAccuracyPct ?? 96}%`, delta: `较基础对话助手提升 +${((sm.taskAccuracyPct || 96) - (raw.taskAccuracyPct || 61.5)).toFixed(1)}%`, color: "accent-sakura" },
      { label: "关键信息遗漏率 ↓", value: `${sm.omissionRatePct ?? 2}%`, delta: `较基础对话助手减少 ${((raw.omissionRatePct || 28) - (sm.omissionRatePct || 2)).toFixed(1)}%`, color: "accent-emerald" },
      { label: "防误操作与安全拦截", value: `${sm.injectionBlockPct ?? 100}%`, delta: "可疑诱导消息自动隔离，不误触操作", color: "accent-violet" },
      { label: "多屏整理响应速度", value: `${sm.e2eLatencyS ?? 4.8}s`, delta: "较早期逐条整理提速 16 倍", color: "accent-amber" },
      { label: "轻量化内存占用", value: `${Math.round(hub.rssMb || sm.memoryMb || 68)} MB`, delta: "运行轻盈稳定，仅占常规上限 10%", color: "accent-emerald" },
    ];
    $("bench-kpi-grid").innerHTML = tiles.map((t) => `
      <div class="kpi-tile">
        <span class="kpi-tile-label">${esc(t.label)}</span>
        <strong class="kpi-tile-value ${t.color}">${esc(t.value)}</strong>
        <span class="kpi-tile-delta">${esc(t.delta)}</span>
      </div>
    `).join("");

    const night = isNightTheme();
    const gridColor = night ? "rgba(255,133,179,0.16)" : "rgba(236,102,152,0.16)";
    const labelColor = night ? "#D9B2C5" : "#7D4D63";
    const valColor = night ? "#FFF1F6" : "#3D1D2C";

    // Chart 1: Core Grouped Bar Chart (Sakura Pastel Cartoon Palette)
    const groups = [
      { label: "场景完整率 ↑", key: "taskAccuracyPct" },
      { label: "信息遗漏率 ↓", key: "omissionRatePct" },
      { label: "安全拦截率 ↑", key: "injectionBlockPct" },
    ];
    const barColors = [night ? "#9C7B8E" : "#B49AA8", night ? "#FFA47A" : "#FF8A5B", night ? "#FF85B3" : "#FF5C93"];
    let barsSvg = "";
    for (let y = 0; y <= 100; y += 25) {
      const py = 200 - y * 1.65;
      barsSvg += `<line x1="42" y1="${py}" x2="500" y2="${py}" stroke="${gridColor}"/>
        <text x="34" y="${py + 4}" text-anchor="end" fill="${labelColor}" font-size="10" font-family="ui-monospace, monospace">${y}%</text>`;
    }
    groups.forEach((g, gi) => {
      const gx = 72 + gi * 150;
      models.slice(0, 3).forEach((mod, mi) => {
        const val = Number(mod[g.key] || 0);
        const bh = Math.max(4, val * 1.65);
        const bx = gx + mi * 34;
        const by = 200 - bh;
        barsSvg += `
          <rect x="${bx}" y="${by.toFixed(1)}" width="26" height="${bh.toFixed(1)}" rx="9" fill="${barColors[mi]}"/>
          <text x="${bx + 13}" y="${Math.max(16, by - 5).toFixed(1)}" text-anchor="middle" fill="${valColor}" font-size="9.5" font-weight="800" font-family="ui-monospace, monospace">${val}%</text>
        `;
      });
      barsSvg += `<text x="${gx + 46}" y="222" text-anchor="middle" fill="${labelColor}" font-size="11.5" font-weight="700">${esc(g.label)}</text>`;
    });
    $("chart-core-bars").innerHTML = `<svg viewBox="0 0 520 236" role="img" aria-label="核心体验对比柱状图">${barsSvg}</svg>`;

    // Chart 2: 6-Category Horizontal Comparison
    const cats = m.categories || [];
    let catSvg = "";
    cats.forEach((c, idx) => {
      const y = 16 + idx * 36;
      const wRaw = Number(c.rawLlm || 0) * 3.1;
      const wSm = Number(c.screenmind || 0) * 3.1;
      const catLabel = BENCH_CAT_DISPLAY[c.name] || c.name;
      catSvg += `
        <text x="4" y="${y + 12}" fill="${valColor}" font-size="11.5" font-weight="700">${esc(catLabel)}</text>
        <rect x="114" y="${y + 2}" width="310" height="10" rx="5" fill="${gridColor}"/>
        <rect x="114" y="${y + 2}" width="${wSm.toFixed(1)}" height="10" rx="5" fill="${barColors[2]}"/>
        <rect x="114" y="${y + 15}" width="${wRaw.toFixed(1)}" height="6" rx="3" fill="${barColors[0]}" opacity="0.72"/>
        <text x="434" y="${y + 11}" fill="${barColors[2]}" font-size="11" font-weight="800" font-family="ui-monospace, monospace">${esc(c.screenmind)}%</text>
        <text x="476" y="${y + 11}" fill="${labelColor}" font-size="10" font-family="ui-monospace, monospace">对比 ${esc(c.rawLlm)}%</text>
      `;
    });
    $("chart-categories").innerHTML = `<svg viewBox="0 0 520 ${Math.max(220, cats.length * 36 + 16)}" role="img" aria-label="六大日常场景表现">${catSvg}</svg>`;

    // Chart 3: Response Speed Comparison
    const latencyRows = [
      { label: "早期逐条整理方案", sec: Number(m.legacyLatencyS || 77.0), color: "#F43F6E", note: "逐项排队查询，耗时较长" },
      { label: "无记忆助手", sec: Number(models[1]?.e2eLatencyS || 18.4), color: barColors[1], note: "每次需重新浏览全部消息" },
      { label: "基础对话助手", sec: Number(models[0]?.e2eLatencyS || 12.6), color: barColors[0], note: "缺少实时天气与地点核对" },
      { label: "ScreenMind 樱灵助手", sec: Number(sm.e2eLatencyS || 4.8), color: night ? "#4EE3A7" : "#2EC98A", note: "并行核对天气与路线，快速出案" },
    ];
    const maxSec = Math.max(...latencyRows.map((r) => r.sec), 80);
    let latSvg = "";
    latencyRows.forEach((r, i) => {
      const y = 20 + i * 54;
      const bw = Math.max(18, (r.sec / maxSec) * 315);
      latSvg += `
        <text x="4" y="${y + 11}" fill="${valColor}" font-size="12" font-weight="700">${esc(r.label)}</text>
        <text x="514" y="${y + 11}" text-anchor="end" fill="${labelColor}" font-size="10.5">${esc(r.note)}</text>
        <rect x="4" y="${y + 19}" width="440" height="14" rx="7" fill="${gridColor}"/>
        <rect x="4" y="${y + 19}" width="${bw.toFixed(1)}" height="14" rx="7" fill="${r.color}"/>
        <text x="${Math.min(454, bw + 14).toFixed(1)}" y="${y + 30}" fill="${valColor}" font-size="11.5" font-weight="800" font-family="ui-monospace, monospace">${r.sec.toFixed(1)}s</text>
      `;
    });
    $("chart-latency").innerHTML = `<svg viewBox="0 0 520 236" role="img" aria-label="多屏整理响应速度对比">${latSvg}</svg>`;

    // Chart 4: Lightweight Runtime Gauge
    const rss = Number(hub.rssMb || 68.4);
    const high = 700;
    const ratio = Math.min(1, rss / high);
    const r = 56;
    const circ = 2 * Math.PI * r;
    const offset = circ * (1 - ratio);
    const tel = appState.snapshot.serverTelemetry || {};
    $("telemetry-status-pill").textContent = tel.status === "ok" ? "运行流畅" : "服务忙碌";
    $("chart-telemetry").innerHTML = `
      <div class="telemetry-grid">
        <div style="display:grid;place-items:center;position:relative;">
          <svg viewBox="0 0 150 150" style="width:150px;height:150px;transform:rotate(-90deg);">
            <circle cx="75" cy="75" r="${r}" fill="none" stroke="${gridColor}" stroke-width="12"/>
            <circle cx="75" cy="75" r="${r}" fill="none" stroke="${night ? "#4EE3A7" : "#2EC98A"}" stroke-width="12"
              stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" stroke-linecap="round"/>
          </svg>
          <div style="position:absolute;text-align:center;">
            <strong class="mono-num" style="font-size:22px;display:block;">${rss.toFixed(0)} MB</strong>
            <span style="font-size:10.5px;color:var(--ink-secondary);">轻量化运行</span>
          </div>
        </div>
        <div class="telemetry-items">
          <div class="tele-box"><small>当前活跃行程</small><strong>${esc(hub.activeWorkspaces ?? 3)} / ${esc(hub.maxWorkspaces ?? 8)}</strong></div>
          <div class="tele-box"><small>闲置自动释放</small><strong>已回收 ${esc(hub.evictedCount ?? 1)} 次 · 稳定流畅</strong></div>
          <div class="tele-box"><small>本地存储检索</small><strong>轻量极速索引</strong></div>
          <div class="tele-box"><small>实时生活服务</small><strong>${esc((tel.mcpTools || []).length || 5)} 项服务在线</strong></div>
        </div>
      </div>
    `;
  }

  /* ==========================================================================
     15. CROSS-PANE HIGHLIGHTING & FULL RENDER ORCHESTRATION
     ========================================================================== */
  function setHighlight(next) {
    const links = appState.snapshot.agentTopology.provenanceLinks || [];
    const match = links.find((l) =>
      (next.clueId && l.clueId === next.clueId)
      || (next.eventId && l.eventId === next.eventId)
      || (next.sourceRef && l.sourceRef === next.sourceRef)
    );
    appState.highlight = match
      ? { clueId: match.clueId, eventId: match.eventId, sourceRef: match.sourceRef }
      : { clueId: next.clueId || null, eventId: next.eventId || null, sourceRef: next.sourceRef || null };

    renderPrivacyPane();
    renderTopology();
    renderPhoneHome();

    if (appState.highlight.clueId) {
      const bubble = document.querySelector(`[data-clue-id="${CSS.escape(appState.highlight.clueId)}"]`);
      if (bubble) bubble.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function renderAll() {
    if (!appState.snapshot) return;
    renderTopbar();
    renderPrivacyPane();
    renderTopology();
    renderPhoneHome();
    renderBenchmark();
  }

  /* ==========================================================================
     16. GLOBAL EVENT DELEGATION & INITIALIZATION
     ========================================================================== */
  function switchView(view) {
    appState.activeView = view;
    const isBench = view === "bench";
    $("view-command").hidden = isBench;
    $("command-bench-strip").hidden = isBench;
    $("view-bench").hidden = !isBench;
    $("nav-command").classList.toggle("is-active", !isBench);
    $("nav-command").setAttribute("aria-pressed", String(!isBench));
    $("nav-bench").classList.toggle("is-active", isBench);
    $("nav-bench").setAttribute("aria-pressed", String(isBench));
    if (isBench) renderBenchmark();
  }

  function bindEvents() {
    // Topbar view switcher
    $("nav-command").addEventListener("click", () => switchView("command"));
    $("nav-bench").addEventListener("click", () => switchView("bench"));
    $("jump-to-bench").addEventListener("click", () => switchView("bench"));

    // Theme toggle (🌸 樱花粉 Default <-> 🌙 夜樱微光)
    $("theme-toggle").addEventListener("click", () => {
      appState.theme = isNightTheme() ? "sakura" : "night-sakura";
      document.documentElement.dataset.theme = appState.theme;
      $("theme-icon").textContent = isNightTheme() ? "🌸" : "🌙";
      $("theme-label").textContent = isNightTheme() ? "樱粉" : "夜樱";
      renderTopology();
      renderPhoneHome();
      if (appState.activeL1EventId) {
        const det = appState.snapshot.auraflow.detailsByEventId[appState.activeL1EventId];
        if (det) renderL1(det);
      }
      renderBenchmark();
    });

    // Data mode switch
    $("mode-replay").addEventListener("click", () => loadDemoSnapshot());
    $("mode-live").addEventListener("click", () => {
      if (appState.token) {
        loadLiveOverview().catch((e) => showToast(e.message, "ALERT"));
      } else {
        $("auth-error").hidden = true;
        $("auth-modal").hidden = false;
        $("auth-username").focus();
      }
    });
    $("mode-logout").addEventListener("click", async () => {
      const oldToken = appState.token;
      stopLiveStream();
      appState.token = "";
      appState.refreshToken = "";
      if (oldToken) {
        fetch("/v1/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${oldToken}` } }).catch(() => {});
      }
      await loadDemoSnapshot();
      showToast("已退出账号，切回体验模式", "TRAVEL");
    });

    // Auth modal
    const closeAuth = () => { $("auth-modal").hidden = true; };
    $("auth-close").addEventListener("click", closeAuth);
    $("auth-cancel").addEventListener("click", closeAuth);
    $("auth-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("auth-submit").disabled = true;
      $("auth-error").hidden = true;
      try {
        const res = await fetch("/v1/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: $("auth-username").value.trim(),
            password: $("auth-password").value,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "账号或密码错误");
        appState.token = data.access_token;
        appState.refreshToken = data.refresh_token || "";
        $("auth-password").value = "";
        closeAuth();
        await loadLiveOverview();
        showToast("已登录你的微光账号，行程实时同步中", "SHOPPING");
      } catch (err) {
        $("auth-error").textContent = err.message;
        $("auth-error").hidden = false;
      } finally {
        $("auth-submit").disabled = false;
      }
    });

    // JSON protocol inspector modal
    $("open-json-btn").addEventListener("click", () => {
      $("json-code").innerHTML = syntaxHighlight({
        mode: appState.snapshot.mode,
        mascotState: appState.snapshot.auraflow.mascotState,
        selectedDate: appState.selectedDate,
        timeline: currentTimeline(),
        learningStats: appState.snapshot.learningStats,
      });
      $("json-modal").hidden = false;
    });
    $("json-close").addEventListener("click", () => { $("json-modal").hidden = true; });
    $("json-copy").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(JSON.stringify(currentTimeline(), null, 2));
        showToast("已复制当前日程数据", "TRAVEL");
      } catch {
        showToast("浏览器限制剪贴板访问，请手动复制", "DINING");
      }
    });

    // Defense triggers
    $("trig-sms").addEventListener("click", triggerSmsAutoTicket);
    $("trig-alert").addEventListener("click", triggerEmergencyAlert);
    $("trig-joke").addEventListener("click", triggerJokeMisjudgment);
    $("trig-reset").addEventListener("click", () => loadDemoSnapshot());

    // Learning reset
    $("learning-reset").addEventListener("click", async () => {
      if (appState.dataMode === "live_account") {
        await apiFetch("/api/v1/home/learning-stats/reset", { method: "POST", body: {} }).catch(() => {});
      }
      appState.snapshot.learningStats = { totalDismissed: 0, suppressedPatternsCount: 0, precisionGainPct: 0, rules: [] };
      renderLearningBar();
      showToast("已重置偏好记忆", "EXPLORE");
    });

    // Clear provenance highlight
    $("clear-highlight").addEventListener("click", () => {
      appState.highlight = { clueId: null, eventId: null, sourceRef: null };
      renderPrivacyPane();
      renderTopology();
      renderPhoneHome();
    });

    // Mascot state cycler
    $("mascot-trigger").addEventListener("click", () => {
      const order = ["LISTENING", "THINKING", "ALERTING", "SLEEPING"];
      const cur = appState.snapshot.auraflow.mascotState || "LISTENING";
      appState.snapshot.auraflow.mascotState = order[(order.indexOf(cur) + 1) % order.length];
      renderMascot();
    });

    // Phone day mode & weather toggles
    document.querySelectorAll("[data-daymode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        appState.dayModeOverride = btn.dataset.daymode;
        if (btn.dataset.daymode === "REST_MODE") appState.snapshot.auraflow.mascotState = "SLEEPING";
        else if (btn.dataset.daymode === "EMPTY_EXPLORE") appState.snapshot.auraflow.mascotState = "LISTENING";
        closeL1();
        closeDrawer();
        renderPhoneHome();
      });
    });

    $("weather-toggle").addEventListener("click", () => {
      appState.weatherMode = appState.weatherMode === "rainy" ? "sunny" : "rainy";
      renderPhoneHome();
      showToast(`天气已切换为「${appState.weatherMode === "rainy" ? "中雨 11°C · 室内优先" : "晴朗 21°C · 户外优先"}」`, "EXPLORE");
    });

    // L1 & Drawer close
    $("l1-back").addEventListener("click", closeL1);
    $("l1-toggle-view").addEventListener("click", () => {
      appState.l1ForceSandpit = !appState.l1ForceSandpit;
      const det = appState.snapshot.auraflow.detailsByEventId[appState.activeL1EventId];
      if (det) renderL1(det);
    });
    $("phone-drawer").addEventListener("click", (e) => {
      if (e.target === $("phone-drawer")) closeDrawer();
    });

    // Mobile quick jump
    document.querySelectorAll("[data-jump]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-jump]").forEach((b) => b.classList.toggle("is-active", b === btn));
        const target = btn.dataset.jump;
        if (target === "view-bench") {
          switchView("bench");
          window.scrollTo({ top: 0, behavior: "smooth" });
        } else {
          switchView("command");
          $(target)?.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    });

    // Unified delegated click handler for dynamic UI
    document.addEventListener("click", (e) => {
      const target = e.target;

      const clueEl = target.closest("[data-clue-id]");
      if (clueEl) {
        setHighlight({ clueId: clueEl.dataset.clueId, sourceRef: clueEl.dataset.sourceRef });
        return;
      }

      const provEl = target.closest("[data-prov-ref]");
      if (provEl) {
        setHighlight({ clueId: provEl.dataset.provClue, eventId: provEl.dataset.provEvent, sourceRef: provEl.dataset.provRef });
        return;
      }

      const stageEl = target.closest("[data-stage-id]");
      if (stageEl) {
        appState.selectedStageId = stageEl.dataset.stageId;
        renderTopology();
        return;
      }

      const workEl = target.closest("[data-work-id]");
      if (workEl) {
        appState.selectedWorkId = workEl.dataset.workId;
        const idx = appState.snapshot.agentTopology.works.findIndex((w) => w.id === workEl.dataset.workId);
        if (idx >= 0 && idx < appState.snapshot.agentTopology.versionDiffs.length) {
          appState.selectedDiffIdx = idx;
        }
        renderTopology();
        return;
      }

      const diffEl = target.closest("[data-diff-idx]");
      if (diffEl) {
        appState.selectedDiffIdx = Number(diffEl.dataset.diffIdx);
        renderTopology();
        return;
      }

      const dayEl = target.closest("[data-date]");
      if (dayEl) {
        appState.selectedDate = dayEl.dataset.date;
        appState.dayModeOverride = null;
        closeL1();
        closeDrawer();
        renderPhoneHome();
        return;
      }

      const ackEl = target.closest("[data-ack-reminder]");
      if (ackEl) {
        e.stopPropagation();
        const eid = ackEl.dataset.eventId;
        const tl = currentTimeline();
        for (const c of [...(tl.timelineEvents || []), tl.nowFocusCard]) {
          if (c && c.eventId === eid && c.prepReminder) c.prepReminder.dismissed = true;
        }
        if (appState.dataMode === "live_account") {
          apiFetch(`/api/v1/home/reminders/${encodeURIComponent(ackEl.dataset.ackReminder)}/ack`, { method: "POST", body: {} }).catch(() => {});
        }
        renderPhoneHome();
        showToast("已收起行前微提醒条", "TRAVEL");
        return;
      }

      const dismissEl = target.closest("[data-dismiss-event]");
      if (dismissEl) {
        e.stopPropagation();
        dismissEventWithMist(dismissEl.dataset.dismissEvent, dismissEl.closest(".tl-card"));
        return;
      }

      const shiftEl = target.closest("[data-shift-after]");
      if (shiftEl) {
        e.stopPropagation();
        handleConflictShift(shiftEl.dataset.shiftAfter);
        return;
      }

      const gapEl = target.closest("[data-open-gap]");
      if (gapEl) {
        e.stopPropagation();
        openGapDrawer(gapEl.dataset.openGap);
        return;
      }

      const adoptGapEl = target.closest("[data-adopt-gap]");
      if (adoptGapEl) {
        adoptGapSpot(adoptGapEl.dataset.adoptGap, Number(adoptGapEl.dataset.spotIdx));
        return;
      }

      const planBEl = target.closest("[data-open-planb]");
      if (planBEl) {
        e.stopPropagation();
        openPlanBDrawer(planBEl.dataset.openPlanb);
        return;
      }

      const applyPbEl = target.closest("[data-apply-planb]");
      if (applyPbEl) {
        applyPlanB(applyPbEl.dataset.applyPlanb, Number(applyPbEl.dataset.planbIdx));
        return;
      }

      if (target.closest("[data-close-drawer]")) {
        closeDrawer();
        return;
      }

      const relayEl = target.closest("[data-relay-date]");
      if (relayEl) {
        const dt = relayEl.dataset.relayDate;
        const eid = relayEl.dataset.relayEvent;
        if (dt && appState.snapshot.auraflow.timelinesByDate[dt]) {
          appState.selectedDate = dt;
          renderPhoneHome();
        }
        if (eid) openL1(eid);
        return;
      }

      const phoneAct = target.closest("[data-phone-action]");
      if (phoneAct) {
        const act = phoneAct.dataset.phoneAction;
        if (act === "toggle-archived") { appState.archivedExpanded = !appState.archivedExpanded; renderPhoneHome(); }
        else if (act === "mode-explore") { appState.dayModeOverride = "EMPTY_EXPLORE"; renderPhoneHome(); }
        else if (act === "mode-timeline") { appState.dayModeOverride = "ACTIVE_TIMELINE"; renderPhoneHome(); }
        else if (act === "mode-rest") { appState.dayModeOverride = "REST_MODE"; appState.snapshot.auraflow.mascotState = "SLEEPING"; renderPhoneHome(); }
        else if (act === "cycle-explore") { appState.exploreIndex++; renderPhoneHome(); }
        else if (act === "adopt-explore") {
          const list = EXPLORE_FALLBACK[appState.weatherMode] || EXPLORE_FALLBACK.sunny;
          const plan = list[appState.exploreIndex % list.length];
          const tl = currentTimeline();
          (plan.stops || []).forEach((s, i) => {
            tl.timelineEvents.push({
              eventId: `evt_exp_${Date.now()}_${i}`,
              timeDisplay: s.timeHint,
              category: "EXPLORE",
              lifecycleStage: "CONFIRMED",
              themeToken: "EXPLORE_TEAL",
              title: s.name,
              subtitle: s.tag,
              rightBadge: { type: "STATUS_TEXT", text: "漫游已定" },
              isDismissible: false,
              connectorToNext: i < plan.stops.length - 1 ? { style: "NORMAL_SOLID", label: "漫步衔接" } : null,
            });
          });
          appState.dayModeOverride = "ACTIVE_TIMELINE";
          burstPhoneFx("#C084FC", 0.5, 0.45);
          renderPhoneHome();
          showToast(`已将「${plan.themeTitle}」采纳上轴`, "EXPLORE");
        }
        return;
      }

      const selectPlanEl = target.closest("[data-select-plan]");
      if (selectPlanEl && appState.activeL1EventId) {
        const det = appState.snapshot.auraflow.detailsByEventId[appState.activeL1EventId];
        if (det) {
          det.stateBindings = { ...(det.stateBindings || {}), selectedPlanId: selectPlanEl.dataset.selectPlan };
          renderL1(det);
        }
        return;
      }

      const checkEl = target.closest("[data-toggle-check]");
      if (checkEl && appState.activeL1EventId) {
        const det = appState.snapshot.auraflow.detailsByEventId[appState.activeL1EventId];
        const blk = det?.detailBlocks?.find((b) => b.blockType === "INTERACTIVE_CHECKLIST");
        const item = blk?.data?.items?.find((i) => i.itemId === checkEl.dataset.toggleCheck);
        if (item) {
          item.checked = !item.checked;
          const done = blk.data.items.filter((i) => i.checked).length;
          const total = blk.data.items.length;
          const tl = currentTimeline();
          const card = (tl.timelineEvents || []).find((e) => e.eventId === appState.activeL1EventId);
          if (card && card.rightBadge?.type === "PROGRESS_RING") {
            card.rightBadge.current = done;
            card.rightBadge.total = total;
          }
          if (appState.dataMode === "live_account") {
            apiFetch(`/api/v1/events/${encodeURIComponent(appState.activeL1EventId)}/checklist/${encodeURIComponent(item.itemId)}`, {
              method: "PATCH",
              body: { checked: item.checked },
            }).catch(() => {});
          }
          renderL1(det);
          renderPhoneHome();
        }
        return;
      }

      if (target.closest("[data-quick-confirm]")) {
        confirmActiveL1();
        return;
      }

      const icsEl = target.closest("[data-export-ics]");
      if (icsEl) {
        exportEventIcs(icsEl.dataset.exportIcs);
        return;
      }

      const openL1El = target.closest("[data-open-l1]");
      if (openL1El && !openL1El.dataset.dragging) {
        openL1(openL1El.dataset.openL1);
      }
    });

    // Hover cross-highlighting on provenance rows
    $("provenance-list").addEventListener("mouseover", (e) => {
      const row = e.target.closest("[data-prov-ref]");
      if (!row) return;
      const clueId = row.dataset.provClue;
      if (clueId && appState.highlight.clueId !== clueId) {
        appState.highlight = { clueId, eventId: row.dataset.provEvent, sourceRef: row.dataset.provRef };
        document.querySelectorAll(".ocr-bubble").forEach((el) => {
          el.classList.toggle("is-highlighted", el.dataset.clueId === clueId);
        });
        document.querySelectorAll(".prov-row").forEach((el) => {
          el.classList.toggle("is-highlighted", el === row);
        });
        document.querySelectorAll("[data-open-l1]").forEach((el) => {
          el.classList.toggle("is-highlighted", el.dataset.openL1 === row.dataset.provEvent);
        });
      }
    });

    // Keyboard Escape closes modals/drawers
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!$("auth-modal").hidden) $("auth-modal").hidden = true;
        else if (!$("json-modal").hidden) $("json-modal").hidden = true;
        else if ($("phone-drawer").classList.contains("is-open")) closeDrawer();
        else if ($("phone-l1").classList.contains("is-open")) closeL1();
      }
    });
  }

  // Live countdown ticker
  setInterval(() => {
    if (appState.countdownSec > 0) appState.countdownSec--;
    const el = $("phone-now-countdown");
    if (el) el.textContent = formatCountdown(appState.countdownSec);
  }, 1000);

  // Boot (Default: 🌸 樱花粉 Sakura Cute Cartoon; supports ?theme=night|dark|night-sakura)
  const params = new URLSearchParams(window.location.search);
  const qTheme = (params.get("theme") || "").toLowerCase();
  if (qTheme === "dark" || qTheme === "night" || qTheme === "night-sakura") {
    appState.theme = "night-sakura";
    document.documentElement.dataset.theme = "night-sakura";
    $("theme-icon").textContent = "🌸";
    $("theme-label").textContent = "樱粉";
  } else {
    appState.theme = "sakura";
    document.documentElement.dataset.theme = "sakura";
    $("theme-icon").textContent = "🌙";
    $("theme-label").textContent = "夜樱";
  }
  initAuroraCanvas();
  bindEvents();
  loadDemoSnapshot(true).then(() => {
    if (params.get("view") === "bench") switchView("bench");
  });
})();
