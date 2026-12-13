# 私人德州扑克

React + TypeScript + FastAPI + PostgreSQL 的单房间无上限德州扑克，支持 2～12 人、实时观战、管理台、边池、双分录筹码流水和故障恢复。筹码仅为虚拟积分，无支付、提现或抽水。

当前版本为 **v1.6.0**，更新内容见 [1.6.0 更新说明](docs/change-v1.6.md)。上一版本见 [1.5.0 更新说明](docs/change-v1.5.md)。

## 安装与启动

需要 Docker Engine 与 Docker Compose 插件。在项目根目录执行：

```bash
cp .env.example .env
bash scripts/init_env.sh
docker compose up -d --build
docker compose ps
curl --fail http://localhost:8000/health/ready
```

在浏览器打开 `http://localhost:8000`，管理页面为 `/admin`。远程访问时由部署者自行配置域名、HTTPS、访问来源和防火墙。

`init_env.sh` 为数据库、会话和首个管理员生成随机配置，只填充空缺值；`.env` 权限为 0600。首个管理员的用户名和密码保存在本地 `.env` 的 `BOOTSTRAP_ADMIN_USERNAME` 与 `BOOTSTRAP_ADMIN_PASSWORD`，可在首次启动前自行设置。没有通用默认账号密码，首次登录仍需改密。数据库已有管理员时，启动不会根据环境变量创建额外管理员或覆盖原账号、密码、余额。

普通账号由管理员创建。不要提交 `.env`、备份、数据库导出、部署截图或运行报告；`.env.example` 仅保留空值模板。

## 日常操作

在项目根目录执行：

```bash
docker compose logs -f --tail=100 app
docker compose restart app
docker compose stop
# 恢复服务，保留数据库数据
docker compose up -d
bash scripts/backup.sh
bash scripts/restore.sh ./backups/backup.dump
bash scripts/smoke_test.sh
```

不要执行 `docker compose down -v`，它会删除数据库卷。升级前先备份，保留旧镜像和相应数据库备份，再构建并启动新版本。详细步骤见 [部署与运维](docs/operations.md)。

## 游戏功能

- 至少两名非暂离玩家入座且全部准备后自动发牌，最多 12 座。两人局只设大盲，三人及以上设大小盲。暂离保座 5 分钟，当前参赛者从本手结束后开始暂离。
- 下注金额表示本轮累计下注总额；可选 1/3 池、半池、2/3 池、满池，或切换到倍数模式。快捷键和 All-in 只填金额，再由玩家确认。
- 个人菜单可更换头像、查看好友战绩；手牌记录支持翻页、按手数查询和只看自己参与的牌局。
- 管理台「房间配置」可重置牌桌。确认后永久清除牌局历史并清空座位，下一手从第 1 手开始，保留账号、余额、累计盈亏、流水和审计。
- 玩家可以补码、减码；弃牌后即可补码，新增筹码下一手可用。所有筹码变化保留双分录流水。
- 累计盈亏只统计已结算牌局，补减码和管理员调整不计入；管理员可以清零累计盈亏。
- 结算后参赛者可以选择亮牌。观众只能看到已公开的手牌。全下支持投票发两次，按牌面和底池分别结算。
- 固定座位环始终展示，本人位于底部正中；底牌逐张发，三张翻牌同时亮出，发完开始行动倒计时，底部操作区在不同阶段保持稳定。
- 摊牌依次展示各玩家的最佳五张牌与牌型，并显示各底池归属和筹码收取动画；亮牌与准备下一手可以分别操作。
- 个人筹码流水按手归类，显示本人底牌、中文操作、变动额及前后余额，支持加载更早记录。

## 音效与回合提醒

牌桌右上角个人菜单可设置音效和系统回合通知。在 HTTPS 或 localhost 上允许浏览器通知并保持牌桌打开，切换标签页或窗口后，轮到本人可收到提醒。音效参考 [PokerTH Web Client](https://github.com/narmod/pokerth-web-client) 按动作区分的做法，采用 [Kenney Casino Audio](https://kenney.nl/assets/casino-audio)（CC0）。

## 开发与测试

后端规则测试：

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/pytest -q tests/test_game.py tests/test_room.py
```

前端测试与构建：

```bash
cd frontend
npm ci
npm test
npm run build
```

完整后端测试通过 `bash scripts/test.sh` 使用独立临时数据库执行。API、浏览器与故障测试只能连接一次性测试服务，详见 [测试说明](docs/testing.md)。

## 文档

- [1.6.0 更新说明](docs/change-v1.6.md)
- [游戏规则](docs/rules.md)
- [功能与接口规范](docs/specification.md)
- [API 与一致性说明](docs/api.md)
- [部署与运维](docs/operations.md)
- [测试说明](docs/testing.md)

## 致谢

感谢 [@ypca-1](https://github.com/ypca-1) 为牌桌交互、全下发牌和个人筹码流水等功能所做的贡献。

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/ypca-1">
        <img src="https://avatars.githubusercontent.com/u/77319271?v=4" width="96" height="96" alt="ypca-1 的 GitHub 头像" />
        <br />
        <sub><b>ypca-1</b></sub>
      </a>
    </td>
  </tr>
</table>
