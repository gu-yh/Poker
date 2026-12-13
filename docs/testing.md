# 测试说明

API、浏览器、并发和故障测试只允许使用一次性数据库与独立测试服务。测试账号和密码是合成夹具，不用于真实部署。截图与报告写入本地 `artifacts/`，该目录不纳入版本控制。

## 1.6.0 验证（2026-12-13）

- `bash scripts/test.sh`：58 项后端测试、8 项前端测试通过，TypeScript 检查及生产构建通过。
- 回归用例覆盖观众不打断开局、跨街跟注金额、断线重试、暂离与到期、快捷下注取整、头像、手牌查询、战绩，以及重置权限、版本冲突、幂等和下一手编号。
- 在一次性数据库上用浏览器和独立玩家连接验证：暂离与返回、两人正常开局、图片头像同步、半池和满池填值、行动权切换清空金额、战绩与历史详情、管理台确认重置及其他窗口同步。检查 320、390、844、1366 像素宽度的快捷按钮。
- 在隔离数据库副本执行 `0002 → 0003`，对比账号、会话、账户、流水、手牌、行动、命令、审计八张表的原有字段摘要，全部一致，账本校验通过。

## 1.5.0 验证（2026-11-30）

- `bash scripts/test.sh`：在独立临时 PostgreSQL 库执行后端测试，54 项通过；前端 7 项通过，TypeScript 检查与 Vite 生产构建通过。
- 后端覆盖单/双牌面与投票截止、可见性、弃牌后补码及筹码守恒、摊牌结果、个人流水与分页、初始化和维护操作。
- 前端覆盖金额与座位模型、个人流水中的底牌和中文操作、底池筹码显示。
- 将已有数据库备份恢复到隔离数据库，用新版启动并执行账本校验；通过摘要核对账号、余额、会话、流水、历史牌局及当前手牌保留。

以上为该次实际执行的验证。浏览器端到端、通知权限和长时间故障注入按下文单独运行。

## 规则与前端

规则测试运行方式见 [README](../README.md)。核心规则覆盖合法行动、行动顺序、边池、短额全下、暗牌过滤、重复结算、累计盈亏，以及 10,000 手固定种子的随机模拟。

前端执行 `npm test` 和 `npm run build`，验证金额精度、固定座位视角与布局模型，并执行 TypeScript 检查和生产构建。

## 完整后端测试

在已启动的 Compose 环境、项目根目录运行：

```bash
bash scripts/test.sh
```

脚本创建带随机后缀的临时数据库，执行迁移和测试，退出时删除临时数据库。测试代码通过挂载使用当前源码；正式 app 与数据库保持运行。

管理员初始化测试覆盖私密配置校验、密码哈希、首次改密标记、重复启动不重置已有账号，以及配置变化不创建额外管理员。API 和维护测试是有状态的场景测试，按 `test_api.py`、`test_operations.py` 的顺序执行；不要对已有正式库设置 `TEST_DATABASE=1`。

## 浏览器测试

安装 `backend/requirements.lock` 和 `tests/e2e/requirements.lock` 的依赖，执行 `python -m playwright install --with-deps chromium`。`CHROME_PATH` 指向测试浏览器可执行文件。

创建一次性数据库 `holdem_e2e`，启动独立测试容器，明确设置测试库的 `DATABASE_URL`、随机 `SESSION_SECRET`、`TEST_DATABASE=1`，并挂载 backend 和构建后的 frontend/dist。启动命令为：

```bash
alembic upgrade head
uvicorn tests.e2e_server:app --host 0.0.0.0 --port 8000 --workers 1
```

夹具仅接受 `TEST_DATABASE=1` 和数据库名 `holdem_e2e`，会在该测试进程配置合成管理员凭据与固定牌序。生产入口始终为 `app.main:app`。

测试端口仅绑定回环地址，例如 `127.0.0.1:18000:8000`。然后运行：

```bash
E2E_URL=http://localhost:18000 CHROME_PATH=/path/to/chromium \
  python tests/e2e/run_v14.py
```

`run_v14.py` 验证固定座位、个人视角、不同阶段操作区稳定和多尺寸布局。`run_v13.py` 覆盖发牌动画、盈亏及管理操作；`run_density_v13.py` 覆盖密集座位。`run_runout.py` 用三个玩家和一个观战者验证桌内及后台回合提醒、音效、弃牌补码、双牌面发牌间隔、摊牌和准备。每次运行前重建空测试库，避免首次改密或场景数据干扰。

## 并发与故障恢复

`benchmark_concurrency.py` 要求 `PERF_URL` 指向回环地址的独立测试服务，并设置 `PERF_VERSION`。该服务的新数据库需配置测试专用 `BOOTSTRAP_ADMIN_USERNAME` 与 `BOOTSTRAP_ADMIN_PASSWORD`，对应脚本内合成测试夹具。覆盖真实 WebSocket 连接、并发资金操作、幂等重试与余额收敛。

故障注入脚本创建独立 app 和 PostgreSQL 容器，仅发布回环测试端口。先构建 app 镜像并确保 Compose 网络存在，然后生成随机测试秘密：

```bash
FAULT_DB_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(24))')" \
FAULT_SESSION_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
python tests/e2e/run_recovery.py
```

脚本验证进程被强制停止与数据库中断后的牌序、投入、底池、余额、流水、恢复窗口和幂等结算。成功后删除临时容器；失败时保留供排查。不要将测试容器名或数据库名替换为正式环境名称。
