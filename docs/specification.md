# 功能与接口规范

本规范描述当前游戏行为、权限和接口。版本变更见各版本更新说明，部署配置见 [运维文档](operations.md)。

## 游戏范围

- 单房间无上限德州扑克，支持 2～12 名玩家；筹码为虚拟积分，无支付、提现、兑换或抽水。
- 所有符合资格的入座玩家准备后自动开局。两人局仅扣大盲，三人及以上扣大小盲。
- 座位按物理座号固定排列；客户端围绕本人旋转视角，使本人始终位于底部正中。
- 每手冻结参与者与座位顺序。中途入座者等待下一手；断线与刷新不改变行动截止时间。
- 默认小盲 5、大盲 10、最少买入 200、行动时限 30 秒；管理员可在没有活动手牌时调整配置。
- 完整下注、短额全下、重新开放加注、边池、退款和分池规则见 [游戏规则](rules.md)。

## 账号与权限

- 无公开注册。首个管理员由部署者通过私密环境变量配置，只在空数据库创建；没有通用默认凭据。
- 首次登录必须改密。密码为 8～128 字符，仅存 Argon2id 哈希；用户名为 1～32 位 ASCII 字母、数字或下划线，唯一性不区分大小写。
- 普通账号由管理员创建；管理员可调整虚拟筹码和房间配置、查看流水、清零累计盈亏。管理员账号不可删除或禁用。
- 参赛者只能看到本人、正常摊牌或已主动公开的手牌。观众只能看到已公开手牌，弃牌、退出或重新登录不能改变本手身份权限。
- 牌堆、烧牌、密码哈希、会话资料不通过游戏或管理接口公开。

## 筹码与恢复

- 所有筹码操作记录双分录流水；玩家余额等于对应账户余额，全部账户合计为零。
- 下注目标额是本轮累计投入。补码、减码与管理员调整不计入累计牌局盈亏；弃牌后可立即补码，新增筹码下一手可用。争池者补码及参与者减码须等待结算。
- 余额版本、房间版本、连接代次与请求幂等键用于拒绝过期操作和重复扣款。金额通过十进制字符串传输，前端使用 BigInt。
- PostgreSQL 保存权威房间状态、牌序、投入、底池与流水；单应用进程通过 advisory lock 持有房间。
- 重启恢复已提交状态并提供重连窗口；数据库中断时停止写入。损坏状态或账本进入维护，不自动清零。

## 全下发牌与摊牌

- 下注已锁定且公共牌未发完时进入 VOTING，争池玩家有 15 秒选择发一次或两次。全员同意发两次；任一人选一次或超时则发一次。
- 投票结束后进入 RUNOUT 并公开争池者底牌。每套按街发牌，翻牌三张同时亮出，转牌和河牌分开发，每街约间隔 3 秒。投票前已有公共牌由两套共用。
- 每个主池、边池分别分给各套牌面，奇数筹码归第一套；同套平分的余数按庄家左侧顺时针分配。
- 结算按玩家、牌面依次展示最佳五张与牌型，展示时间至少覆盖全部摊牌页。亮牌和准备下一手互相独立。

## 个人流水与反馈

个人流水按牌局归类，显示当前用户自己的底牌、中文账务操作、变动额与前后余额。买入、减码和管理员调码显示为账户变动。分页游标与字段见 [API 说明](api.md#个人筹码流水)。

牌桌提供切牌、发牌和行动音效、桌内回合提示及可选系统通知。浏览器后台通知需要 HTTPS 或 localhost、用户授权及保持牌桌打开；提醒不会延长实际行动时限。

## HTTP API 契约

金额字段统一十进制整数字符串。修改类请求要求 CSRF、会话校验，游戏类还要求当前 connectionEpoch。统一响应 envelope：成功 {ok:true,data,roomVersion?}，失败 {ok:false,error:{code,message,details?}}，不向客户端暴露堆栈。

### 身份与用户接口

| 方法与路径 | 入参/作用 |
|---|---|
| POST /api/v1/auth/login | username, password；建立 Cookie 会话并返回 CSRF token |
| POST /api/v1/auth/logout | 撤销本人会话 |
| GET /api/v1/auth/me | 当前用户、角色、余额、mustChangePassword、CSRF token |
| POST /api/v1/auth/change-password | oldPassword, newPassword；其他会话全部撤销，当前会话轮换 |
| GET /api/v1/me/ledger | `page` 或 `beforeId` 查询本人流水，含牌局手数与本人底牌；详见 [API 说明](api.md#个人筹码流水) |
| GET /api/v1/room/state | 当前用户过滤后的完整快照 |
| PUT /api/v1/me/avatar | 更新本人头像或恢复默认 |
| GET /api/v1/avatars/{uid}/{digest} | 登录后获取头像缩略图 |
| GET /api/v1/room/standings | 已结算牌局战绩 |
| GET /api/v1/room/hands | 按手数和本人参赛状态筛选，分页公开手牌摘要 |
| GET /api/v1/room/hands/{handId} | 按本手身份过滤的结果与牌面 |

### 房间命令

统一 POST /api/v1/room/commands，正文含 requestId、command、handId（适用时）、connectionEpoch 和 payload。状态命令校验 expectedVersion，资金命令校验本人 expectedBalanceVersion；全下投票按当前手牌与投票资格校验。

支持 ENTER_ROOM、TAKE_SEAT(seatNo)、LEAVE_SEAT、READY、CANCEL_READY、AWAY、RETURN、SPECTATE、LEAVE_ROOM、BUY_IN(amount)、REDUCE_CHIPS(amount)、SHOW_CARDS、VOTE_RUNS(count)、ACT(action,targetTotal?)。

- ENTER_ROOM 在建立有效牌桌连接并拿到 connectionEpoch 后执行，重连恢复不必再次 ENTER_ROOM。
- BUY_IN/REDUCE_CHIPS 校验本人余额版本；ENTER_ROOM 等状态命令校验房间版本。所有写命令均要求幂等。
- VOTE_RUNS 要求当前 handId，count 为 1 或 2；每位争池玩家只能投一次，允许不同玩家并发投票。
- ACT 必须同时匹配 handId、turnToken、expectedVersion、本人行动权；payload 中含 turnToken。
- 对相同 userId/requestId，正文一致则返回原结果；正文不一致返回 IDEMPOTENCY_CONFLICT，不能重新执行。
- 对过期版本返回 STATE_CONFLICT，客户端取新快照；不能盲目改 expectedVersion 后自动重放下注。
- 服务端从会话取得操作者，不信任客户端提交的 userId、role、balance、holeCards 或 pot。

命令例子：

```json
{
  "requestId": "502262a8-7a5d-43ee-9d04-3455c82c8d96",
  "command": "ACT",
  "handId": "hand-uuid",
  "expectedVersion": 184,
  "connectionEpoch": 3,
  "payload": {"action": "RAISE_TO", "targetTotal": "30", "turnToken": "turn-uuid"}
}
```

### 管理 API

| 方法与路径 | 功能 |
|---|---|
| GET /api/v1/admin/users | 搜索及分页 |
| POST /api/v1/admin/users | 创建普通账号，初始筹码 0 |
| PATCH /api/v1/admin/users/{id} | 修改昵称、启用/禁用 |
| POST /api/v1/admin/users/{id}/reset-password | 设置新密码、撤销目标会话 |
| DELETE /api/v1/admin/users/{id} | 软删除，保留审计 |
| POST /api/v1/admin/users/{id}/chips | ADD/SUBTRACT/SET, amount, reason, requestId, expectedBalanceVersion |
| GET /api/v1/admin/ledger | 筹码流水，支持按用户/手牌/时间筛选 |
| GET /api/v1/admin/audit | 管理操作日志 |
| GET /api/v1/admin/room | 房间运行摘要，不返回隐藏牌堆 |
| PATCH /api/v1/admin/room/config | 更新允许配置及 expectedVersion |
| POST /api/v1/admin/room/pause | 暂停下一手 |
| POST /api/v1/admin/room/resume | 允许下一手 |
| POST /api/v1/admin/room/reset | 结算后确认清除历史、释放座位并重置手数 |

常用错误：401 AUTH_REQUIRED/SESSION_REVOKED；403 ADMIN_REQUIRED/MUST_CHANGE_PASSWORD；409 SEAT_TAKEN/STATE_CONFLICT/HAND_IN_PROGRESS/NOT_YOUR_TURN；422 INVALID_AMOUNT/INSUFFICIENT_CHIPS/ILLEGAL_RAISE；429 RATE_LIMITED；503 ROOM_RECOVERING。

## WebSocket 同步与消息权限

连接 /ws/room 使用同源 Cookie，握手校验 Origin、有效会话和账号状态，连接建立后发新 connectionEpoch。禁止将长期登录 token 放在 URL 查询参数中。

客户端仅用 WebSocket 接收快照、事件和心跳；所有持久命令走 HTTP，避免两套下注通道造成重复执行。

服务端消息至少包括 SNAPSHOT、ROOM_UPDATED、HAND_STARTED、PLAYER_ACTED、STREET_CHANGED、TURN_CHANGED、HAND_SETTLED、MEMBERS_CHANGED、SESSION_REVOKED、PING。客户端发 PONG 及轻量同步请求；其余字段不允许作为游戏命令执行。

每条消息带 eventId、roomVersion、handId（适用时）、serverTime 和针对该用户的 payload。SNAPSHOT 至少包含：

- 房间阶段、盲注/买入配置、暂停状态、开局/结算 deadline。
- 全部座位的公开信息、准备截止、在线/离线及等待标记。
- 本手参与者、庄家/盲注、公共牌、底池、当前行动人及 actionDeadline。
- 当前用户身份、余额、手牌、离场/观战意向、legalActions、toCall、minRaiseTo、maxRaiseTo、raiseAllowed。
- 实时快照和历史均按同一规则过滤暗牌。

任何对外状态变化递增 roomVersion；单纯 PING/PONG 不递增。客户端丢版本、乱序或超过事件保留窗口时请求完整快照，不凭动画拼凑最终余额。更新消息可采用完整过滤快照简化第一版；最多 50 人时可接受。

广播发生于数据库提交后；outbox 与业务事务一起落库。若发送失败或发送过程中进程退出，重连快照仍能还原已提交状态。eventId 可重复投递，客户端必须去重；安全过滤在每次投递时重新执行。
