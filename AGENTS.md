# 同桌牌桌开发指南

本指南适用于整个仓库。同桌是一个 2～12 人的私人德州牌桌，使用虚拟筹码。React 和 TypeScript 负责展示，FastAPI 执行牌局命令，PostgreSQL 保存牌局和账本。

## 从哪里改

| 任务 | 代码入口 | 对应测试 |
| --- | --- | --- |
| 发牌、合法行动、全下投票、边池与结算 | `backend/app/game.py` | `backend/tests/test_game.py` |
| 入座、准备、断线、倒计时与下一手 | `backend/app/room.py` | `backend/tests/test_room.py` |
| HTTP 命令、WebSocket 推送、重连与鉴权 | `backend/app/main.py` | `backend/tests/test_api.py` |
| 余额、流水与快照 | `backend/app/persistence.py`、`backend/app/db.py`，表结构迁移在 `backend/alembic/versions/` | `backend/tests/test_api.py`、`backend/tests/test_operations.py` |
| 牌桌、操作区、头像与手牌历史 | `frontend/src/` 下的 `Table.tsx`、`ActionDock.tsx`、`Avatar.tsx`、`HandHistory.tsx` 和 `style.css` | `frontend/tests/`、`tests/e2e/` |
| 管理台、个人流水与动作反馈 | `frontend/src/` 下的 `Admin.tsx`、`PersonalLedger.tsx`、`PotChips.tsx` 和 `tableFeedback.ts` | `frontend/tests/`、`tests/e2e/` |

## 本地启动

在仓库根目录的 Bash 环境中执行。需要 Docker Compose 和 Python 3。初始化脚本会从模板创建缺少的 `.env` 并补齐空值。

```bash
bash scripts/init_env.sh
docker compose up -d --build
docker compose ps
```

服务就绪后，访问 `http://localhost:8000`，用 `/health/ready` 检查状态。Compose 的应用容器会执行 Alembic 迁移并提供构建好的前端。保持单个 Uvicorn worker，同一房间由持有 PostgreSQL 锁的进程推进。首次管理员登录凭据可在本地 `.env` 中查看。部署与备份见[运维说明](docs/operations.md)。

## 修改时要保留的行为

- **底牌可见性**由服务端决定。实时牌桌和手牌历史都走 `game.filtered_hand`。参赛者可见自己的底牌和已公开的牌，观战者只见公开牌。个人流水按登录用户取本人底牌，管理员流水仅展示账务字段。用两个玩家和一个观战者分别检查响应。
- **筹码变动**通过 `persistence.move` 成对写入玩家账户和底池或系统账户。同一事务保存余额、手牌快照与流水。弃牌后补入的筹码下一手可用，累计盈亏只在手牌首次结算时计入。API 中的筹码金额用十进制字符串，前端用 `BigInt` 计算。
- **行动与重试**通过 HTTP 提交，WebSocket 推送按用户过滤的状态。请求结果未知时，重试原请求并复用 `requestId`。收到版本冲突后先同步最新状态。买入、减码校验玩家的余额版本，牌局行动还要核对当前手牌和 `turnToken`。详见[接口约定](docs/api.md)。
- **发牌与计时**以服务端时间为准。翻牌三张同时亮出，转牌和河牌分街揭开。全下跑两套牌需所有争池玩家同意，投票前已有的公共牌两套共用。客户端刷新或重连时，按快照恢复动画进度和剩余行动时间。两人局只扣大盲等私人局约定见[牌桌规则](docs/rules.md)。

## 按改动选测试

- 改动**规则或房间状态**时，在 `backend/` 的 Python 3.12 虚拟环境中执行 `python -m pip install -r requirements.lock`，再运行 `python -m pytest -q tests/test_game.py tests/test_room.py`。这两组测试可以脱离数据库运行。
- 改动**前端**时，在 `frontend/` 使用 Node.js 22，首次安装或锁文件更新后执行 `npm ci`。运行 `npm test` 和 `npm run build`，后者同时执行 TypeScript 类型检查。
- 涉及 **API、数据库或跨层改动**时，在 Compose 服务运行时，从仓库根目录执行 `bash scripts/test.sh`。脚本创建临时 PostgreSQL 库，执行迁移、后端测试、前端测试与构建，然后清理测试库。
- 验证**多人交互与移动布局**时，按[浏览器测试说明](docs/testing.md)启动独立的 `holdem_e2e` 测试服务。全下发牌、亮牌和观战权限查 `tests/e2e/run_runout.py`，座位布局和操作区查 `tests/e2e/run_v14.py`。使用固定牌序的夹具只连接一次性测试库。

## 提交与协作

本仓库只使用 `main` 分支。所有后续修改直接在 `main` 上提交并推送，不创建其他分支。提交前核对目标仓库和分支，说明玩家可见的变化及实际运行的验证，并检查差异，确保本地凭据、数据库备份和测试产物留在工作区。
