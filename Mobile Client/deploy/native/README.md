# Ubuntu 小内存服务器部署

适用于 Ubuntu 24.04 / Python 3.12，以 systemd 管理一个 Uvicorn 进程，复用 Nginx 提供 HTTPS。OCR 在手机端执行，模型调用外部 API；v0.5 默认使用 structured 记忆模式、raw 提取器和中文词法检索，关闭模型检索规划，不安装 Qwen、PyTorch 或 LanceDB。独立证据审阅 Agent 通过外部模型 API 执行。

2 核 / 2 GB 可作为小规模试用配置，实际容量须测量；它不等同于高并发部署方案。服务设置 700 MB 的 MemoryHigh 和 1 GB 的 MemoryMax，并建议启用 2 GiB Swap（`vm.swappiness=20`）作为突发缓冲。用户工作区池采用**安全 LRU 淘汰**（默认驻留上限 `WEIGUANG_MAX_WORKSPACES=8`，仅在无活跃请求、无排队/运行中任务及外部动作时安全执行 WAL checkpoint 并关闭句柄），支持不限数量账号轮转而不触发内存泄漏；SQLite 统一启用 `WAL` + `busy_timeout=5000` + `synchronous=NORMAL` 以保障 SSE/API 并发稳定性。

## 模型配置（Zhipu GLM-5.3-Flash）

推荐主模型为智谱 OpenAI 兼容接口（实测 2 轮工具调用均值约 4.7s，工具调用 100% 稳定）：

- `SCREENMIND_PROVIDER=openai-compatible`
- `SCREENMIND_MODEL_BASE_URL=https://open.bigmodel.cn/api/paas/v4`
- `SCREENMIND_MODEL=glm-5.3-flash`
- `SCREENMIND_MODEL_API_KEY` 仅保存在服务器 `/etc/screenmind/screenmind.env`（由 `/etc/screenmind/zhipu.key` 安全注入，严禁写入仓库或日志）。

切换前先确认已保留 `/etc/screenmind/screenmind.env.bak`（权限 `600`），切换后执行 `sudo systemctl restart screenmind` 并验收 `/v1/agent/health` 返回的 `provider`、`model` 与 `hub` 指标（`active_workspaces`、`evicted_count`、`rss_mb`、`wal_enabled`）。

## 2C2G 主机加固（Swap 与安装包清理）

在 2C2G 主机上启用 2 GiB Swap 并持久化 `vm.swappiness=20`：

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=20' | sudo tee /etc/sysctl.d/99-zz-screenmind-swap.conf
sudo sysctl --system
```

定期清理 `/var/lib/screenmind-releases` 中的过期安装包时，必须保留 `update-debug.json`、`update-pilot.json`、`preview-sakura.json` 引用的 APK 以及最近 2 个历史版本，并校验 `/health` 与 `/download` 返回 HTTP 200。

## 目录与权限

| 路径 | 用途 |
|---|---|
| `/opt/screenmind/app` | 完整仓库，保持 Cloud Agent 与 Mobile Client 相邻 |
| `/opt/screenmind/venv` | 独立 Python 3.12 虚拟环境 |
| `/etc/screenmind/screenmind.env` | 运行配置，root:screenmind，权限 640 |
| `/var/lib/screenmind` | SQLite、事项、动作文件，screenmind 用户可写 |
| `/var/lib/screenmind-releases` | APK 和更新清单，服务只读 |
| `/var/www/screenmind-acme` | 证书验证目录 |

使用专用系统用户 `screenmind`（不可交互登录）。项目源码和虚拟环境由管理员维护，运行用户只需读取。密钥不能写入仓库或安装包。

## 安装与启动

先备份既有站点配置并确认 80/443 的使用情况，不要直接覆盖其他站点。完整上传源码后，在独立虚拟环境安装：

```bash
python3 -m venv /opt/screenmind/venv
/opt/screenmind/venv/bin/pip install -r '/opt/screenmind/app/Mobile Client/backend/requirements.lock.txt'
/opt/screenmind/venv/bin/pip install --no-deps -e '/opt/screenmind/app/Cloud Agent'
/opt/screenmind/venv/bin/pip check
```

按 `screenmind.env.example` 创建 `/etc/screenmind/screenmind.env`，在服务器填入真实模型密钥。复制 `screenmind.service` 到 `/etc/systemd/system/` 后：

```bash
sudo systemd-analyze verify /etc/systemd/system/screenmind.service
sudo systemctl daemon-reload
sudo systemctl enable --now screenmind
curl --fail http://127.0.0.1:8765/health
```

将 `nginx-http.conf` 安装为 Nginx 站点并启用。模板域名为 `agent.qwertyuiopasdf.asia`，其他部署须替换。A 记录指向服务器、80/443 放行后运行：

```bash
sudo nginx -t
sudo systemctl reload nginx
sudo certbot --nginx -d agent.qwertyuiopasdf.asia --redirect
sudo systemctl status certbot.timer --no-pager
```

8765 只监听本机，无需对公网开放。站点首页跳转 `/download`；APP 服务地址填写 `https://agent.qwertyuiopasdf.asia`，不加接口路径。

聚会协调和首页地点功能共用高德地图的 Web 服务 Key。将 Key 设为 `/etc/screenmind/screenmind.env` 内的 `SCREENMIND_AMAP_WEB_KEY`，保留文件的现有属主及 `640` 权限。部署后端并重启服务后，用测试账号创建聚会事项，验证地标、周边餐厅和步行路线三类请求。[高德申请 Web 服务 Key](https://lbs.amap.com/api/webservice/create-project-and-key)

## 更新与备份

后端更新：先备份数据、更新源码与依赖，再 `sudo systemctl restart screenmind`，检查健康接口及一次实际任务。APK 没有改动时无需重新发布 APP。

APK 更新：保持原签名并递增 versionCode，用 `scripts/prepare-update.py` 生成清单；先上传 SHA256 命名的 APK、校验完整哈希，最后原子替换 `update-debug.json` 或 `update-pilot.json`。不能让清单指向未传完的文件。

备份应在服务停止后复制完整数据目录，随后恢复服务：

```bash
sudo systemctl stop screenmind
sudo tar -czf /var/backups/screenmind-data.tgz -C /var/lib screenmind
sudo chmod 600 /var/backups/screenmind-data.tgz
sudo systemctl start screenmind
```

备份覆盖前应保留历史版本；配置文件中的密钥另行安全备份。检查 `systemctl status screenmind`、`journalctl -u screenmind`、`free -m` 和 `df -h`。单机磁盘上的备份不能替代异地备份。

## 验收

- 公网 HTTPS `/health` 返回 200，未登录 `/v1/agent/health` 返回 401。
- 注册、登录后，Agent 健康接口显示真实模型提供者。
- 合成日程输入经过真实模型形成候选；用户确认后版本递增；授权后可导出 ICS。
- `/download` 有安装包，旧版本检查返回更新，同版本返回 204，下载文件大小和 SHA256 一致。
- 服务重启后数据保留，systemd 开机启动和证书续期定时器已启用。
- 手机真实安装、登录和更新需另外验收；命令行成功不等同于完成手机端验证。
