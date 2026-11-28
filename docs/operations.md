# 部署与运维

## 服务与持久化

`docker compose` 项目为 friends-holdem，app 发布0.0.0.0:8000，db只在内部网络。数据卷 `friends-holdem_postgres_data`，包含账号、会话、账本、手牌、权威恢复快照。源码目录和app镜像都不是唯一数据副本。Docker开机启动，容器 restart unless-stopped；手工 stop 后需自行 up -d。

`/health/live` 表示进程存活；`/health/ready` 校验数据库和初始化/迁移/恢复加载是否完成。恢复加载后额外有30秒玩家重连窗口，界面会显示倒计时，该期间拒绝游戏命令。健康ready不意味着这个重连窗口已经结束。活动手牌保留handId、牌序、投入、行动人，当前时限调整为窗口结束后30秒（或当手配置时限）。RESULT在窗口后重展8秒（或配置展示时限）。

管理员 `/api/v1/admin/room` 可查看阶段、人数、handId、版本、最后命令时间、数据库状态和维护信息，不包含暗牌或牌堆。应用日志仅记录请求路径、状态码、requestId、handId和版本；不记录请求正文或秘密。

## 备份与恢复

```bash
bash scripts/backup.sh
ls -lh backups/
bash scripts/restore.sh ./backups/backup.dump
```

使用PostgreSQL custom格式pg_dump，UTC文件名，仅保留精确命名匹配的最近7份，不影响其他文件。恢复先备份现有库，停止app避免并发写，单事务pg_restore。校验失败时app保持停止，保留现场。备份含暗牌、牌堆、密码哈希和会话资料，不能置于静态目录或公开分享。定时备份由部署者按需要配置。

## 维护和作废手牌

先查看日志和备份。停止app后才能用CLI取得独占锁：

```bash
docker compose stop app
docker compose run --rm --no-deps app python -m app.cli check-ledger
# 仅在确需取消当前未结算手牌时，明确提供handId和原因：
docker compose run --rm --no-deps app python -m app.cli void-hand --hand-id '实际handId' --reason '具体维护原因'
docker compose up -d app
```

`void-hand`只处理当前未结算手，按可信双分录中本手实际净投入退款，不重复派奖、不猜胜负。托管与投入不一致、参与者不可信或已结算时拒绝退款，回滚所有操作。成功后保留原始秘密快照在内部历史，写VOID及终端审计，并保持下一手暂停；管理员排查后在管理台恢复。损坏快照/账本会进入维护，不静默清零。

## HTTPS与反代

对外部署时配置域名与 HTTPS 证书。反代需转发WebSocket Upgrade/Connection，设置超时至少75秒，并限制可信代理范围。启用 `COOKIE_SECURE=true`、将实际 `https://域名` 加入 `ALLOWED_ORIGINS`。Uvicorn默认只信任本机代理；Docker反代部署时需根据代理网络显式配置可信转发IP，禁止无条件信任公网X-Forwarded-*。不要让数据库对公网监听。

若只需本机访问，在.env设置 `BIND_ADDRESS=127.0.0.1` 后重新up；朋友需SSH隧道、VPN或HTTPS反代。Docker端口发布语义见 [官方文档](https://docs.docker.com/engine/network/port-publishing/)。

部署者应自行配置防火墙和云安全组，仅允许预期来源访问所需端口。外部连通性需从独立设备验证。

## 升级与回滚

升级前备份，将当前镜像另存版本标签，记录源码Git提交和dump文件名。构建新镜像、up -d、检查ready及界面。迁移由启动命令执行。失败时停止app，恢复旧镜像及相应数据库备份，重新校验账本，再启动。不要仅换旧代码连接无法兼容的新数据库结构。

## 首个管理员

首个管理员仅在空数据库中创建，读取私密 `.env` 中的 `BOOTSTRAP_ADMIN_USERNAME` 和 `BOOTSTRAP_ADMIN_PASSWORD`。运行 `bash scripts/init_env.sh` 可生成随机值，也可在首次启动前设置自己的用户名与强密码；不要将实际值写入文档。

配置缺失或格式无效时，新数据库启动会失败。已有管理员时忽略这两个引导变量，不重置账号、密码或筹码。修改 `.env` 不能用于修改已有账号密码；应通过应用的改密流程操作。首次登录后强制改密。
