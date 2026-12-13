# API 与一致性约定

接口路由、请求与错误码见 [功能与接口规范](specification.md)。本实现对写请求校验同源 Origin，登录后再校验 X-CSRF-Token。GET /api/v1/auth/me 返回 CSRF token。Cookie 是不透明随机会话，数据库只存 HMAC-SHA256 摘要，密码为 Argon2id。生产不开放文档端点。

所有筹码值（包括配置中的 smallBlind / bigBlind / minBuyIn）在 HTTP、WebSocket 上为十进制字符串；版本、座位号、时间、时限为数字。筹码改动和买入请求不接受指数、小数和负数。前端金额计算使用 BigInt。

建立 /ws/room 后先收到 SNAPSHOT，payload.me.connectionEpoch 是当前控制代次。再用该代次及最新版本提交 /api/v1/room/commands。正文：

```json
{"requestId":"uuid-or-random-safe-id","command":"ACT","handId":"hand-uuid","expectedVersion":184,"connectionEpoch":3,"payload":{"action":"RAISE_TO","targetTotal":"30","turnToken":"turn-uuid"}}
```

重复 requestId 的相同正文返回原结果；不同正文冲突。requestId 为8～100位字母、数字、下划线或连字符。网络请求结果不明时必须保留原请求重试；STATE_CONFLICT 要先刷新并由玩家重新确认。HTTP 写请求是唯一下注通道，WebSocket 仅 PONG/SYNC。

全量权威快照通过 SNAPSHOT / ROOM_UPDATED / PLAYER_ACTED / MEMBERS_CHANGED 等事件推送，携带 eventId、roomVersion、serverTime。客户端忽略旧版本。新连接接管旧连接。服务端15秒心跳，30秒无PONG视为离线；刷新不能重设行动截止时间。

过滤函数 game.filtered_hand 同时用于实时快照与历史。玩家可以看自己的底牌。其他玩家及观众只可见已经公开的牌。deck、burn、cursor、transfers、内部行动权限字段不投递。管理房间摘要也不包含暗牌。

数据模型采用关系表 + JSON 权威状态：用户、会话、余额账户、双分录流水、幂等请求、动作索引、手牌历史、座位唯一索引、outbox、管理审计单独建表；房间成员及手牌参与者的完整恢复字段保存在 room.snapshot / hands.snapshot。每次命令以房间行锁和版本串行提交这些数据。JSON 并非浏览器本地存储，也不是仅牌局结束才保存。

每笔筹码变动有 player:{uid} 与 system 或 pot:{handId} 的相反分录。底池退款和派奖在同一数据库事务落账。账户合计必须为0，玩家余额必须等于其账户余额，账户必须等于历史分录和；当前活动手的 stack + pot 必须等于 initial 与弃牌后 topUp 的总和。


## 暂离、头像、战绩与重置

- `AWAY` 和 `RETURN` 通过房间命令发送。座位的 `awayAfterHand` 表示预约，`awayUntil` 是保座截止时间（Unix 秒）。暂离者从开局人数及发牌名单中排除。
- `PUT /api/v1/me/avatar` 的 `avatar` 可为内置图案、恢复默认的 null，或 96 × 96 RGBA 像素的 Base64。浏览器居中裁剪，服务端只编码固定尺寸的 PNG。用户与座位快照仅含图案或摘要，登录后按 `GET /api/v1/avatars/{uid}/{digest}` 获取图片。
- `GET /api/v1/room/hands` 支持 `mine=true`、精确手数 `sequence` 和向前翻页的 `before`（不含该手），每页最多 20 手。`GET /api/v1/room/standings?days=7` 返回净盈亏排名，days 为 0（全部）、1、7 或 30。
- `POST /api/v1/admin/room/reset` 需管理员、CSRF、`requestId`、`expectedVersion` 和 `confirmation: "重置牌桌"`。在房间事务内检查活动手牌和未清底池、删除行动和手牌、重置房间、写入审计。房间版本保持递增；客户端根据 `resetVersion` 清理旧弹窗。重复请求返回原结果。
- 连接代次变化后，已成功提交且正文完全一致的请求仍可取回回执。未提交的旧代次请求返回 `STALE_CONNECTION`，需按新状态重新确认。

## 余额、盈亏与动画字段

- `BUY_IN` / `REDUCE_CHIPS`：命令额外提交本人`expectedBalanceVersion`，不比较其他账号改变的房间`expectedVersion`；`payload.amount`为金额字符串。同账号变化返回`BALANCE_CONFLICT`，客户端拉取最新余额后重新确认。完整保留CSRF、connectionEpoch、本手资金锁及requestId校验。资金事务提交即响应，WebSocket随后发送合并后的最新快照；客户端不依赖收到每一个中间版本。
- `POST /api/v1/admin/users/{uid}/chips`：`reason`可省略、为空或全空白；服务端写默认审计原因。`expectedBalanceVersion`及requestId仍必填。
- `GET /api/v1/admin/chips/bulk-preview`：返回全部未删除用户与`handInProgress`，包括离线和禁用者。`POST /api/v1/admin/chips/bulk-set`：正文`{amount:"1000",requestId:"...",expectedBalances:{用户ID:余额版本}}`；同一事务设置所有用户余额，当前有活动手牌或预览后余额变化则整笔拒绝。
- `POST /api/v1/admin/profits/reset`：管理员、CSRF，正文`{requestId:"..."}`，返回count及roomVersion。清零全部账号累计profit并写审计，不动筹码和历史；相同正文重试返回原结果，不能再清除该请求之后新结算的盈亏。通过PROFITS_RESET推送最新状态。
- 用户与座位新增`profit`十进制有符号字符串。只统计SETTLED手牌净结果，数据在派奖事务内一次累计。
- 手牌新增`dealStartedAt`、`dealOrder`、`dealInterval`、`dealUntil`、`boardDealtAt`、`boardUntil`、`actionStartsAt`，均为公开发牌动画的时间安排或玩家ID顺序，时间为Unix秒。牌堆、烧牌及未获授权的暗牌仍不投递。客户端用serverTime校时，过期的动画不重播，迟到但仍在进行的动画从已经走过的时间继续。
- ACT在`actionStartsAt`之前返回DEALING，完整行动倒计时从发完起算。结算展示截止也涵盖剩余发牌时间。
- 两人局`sb="0"`、`sbSeat=null`、只有`bbSeat`扣大盲；三人及以上按原规则。配置maxSeats允许2～12。
- 结算后所有未公开手牌的参赛者均可SHOW_CARDS，包含弃牌者；命令需当前handId，公开会同步到实时状态及历史。

## 全下投票与结算

- `VOTE_RUNS` 提交当前 `handId`、`connectionEpoch`、`requestId` 和 `payload.count`（1 或 2）。服务端按本手与投票人去重，各玩家可同时投票；此命令不要求房间 `expectedVersion` 相同，但仍检查当前手牌、会话、连接代次、投票资格和截止时间。每人只能投一次，重复同一 `requestId` 返回原结果。
- `VOTING` 快照提供 `vote.deadline/cast/eligible/mine`。投票结束后进入 `RUNOUT`，`nextCardAt` 给出下一次发牌时间，`board` 和 `secondBoard` 只包含已发公共牌，`sharedCount` 表示共享张数。
- 结算后，`players[id].showdown` 按牌面顺序列出最佳五张与牌型，`pots[i].runs` 记录每套每池的金额、赢家与分配。未亮牌的弃牌者保留两张空值。

## 个人筹码流水

`GET /api/v1/me/ledger` 按当前登录用户过滤玩家账户，每页最多返回 50 条，按流水 `id` 倒序排列。可用 `page` 兼容原有页码查询；传入 `beforeId` 时，以 `id < beforeId` 取更早记录，优先于页码。下一页使用上一页最后一条的 `id`。

每条记录保留 `id/group/userId/handId/type/delta/before/after/reason/requestId/createdAt`，并新增：

| 字段 | 含义 |
| --- | --- |
| `handSequence` | 关联牌局的手数；账户变动没有关联牌局时为 `null` |
| `holeCards` | 该用户在该手保存的两张有效底牌；无关联、缺失或无效时为 `null` |

`delta/before/after` 为十进制字符串。个人流水只提取本人底牌，不返回其他玩家的牌；管理员流水保持纯账务字段。历史记录直接读取已保存的牌局，升级不回填或改写原有底牌。

## 通知与静态资源

`GET /turn-notifications.js` 提供浏览器通知所用的 Service Worker 脚本。系统通知需安全上下文与浏览器授权；音效与提醒开关由客户端保存，不改变服务端行动截止时间。音效资源随前端打包到 `/assets/table-audio/`。
