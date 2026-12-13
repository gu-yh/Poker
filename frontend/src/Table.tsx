import React, { useEffect, useState, useRef, useCallback } from 'react';
import { api, ApiError, cryptoId } from './api';
import { fmt, integer, stages, fitTable, seatSlots, seatPosition, type User, type State } from './model';
import { useTableFeedback } from './tableFeedback';
import { ChipPayout, PotChips } from './PotChips';
import { Card } from './Card';
import { PersonalLedger } from './PersonalLedger';
import { Modal, Profit, TurnClock, netLabel } from './shared';
import { ActionDock } from './ActionDock';
import { HandHistory, Standings } from './HandHistory';
import { Avatar, AvatarPicker } from './Avatar';
function fetchLedgerPage(beforeId?: number) {
  return api('/me/ledger' + (beforeId === undefined ? '' : '?beforeId=' + beforeId));
}
// CSS timing is captured once per card: room broadcasts never restart a deal.
function DealtCard({
  value,
  at,
  now,
  fromX = 0,
  fromY = -60,
  small = false,
  empty = false,
  highlight = false,
}: {
  highlight?: boolean;
  value?: string | null;
  at?: number;
  now: number;
  fromX?: number;
  fromY?: number;
  small?: boolean;
  empty?: boolean;
}) {
  const [timing] = useState(() => ({ delay: (at ?? 0) - now, animate: !!at && at + 0.48 > now }));
  if (empty) return <Card empty />;
  return (
    <span
      className={'dealt-card ' + (timing.animate ? 'dealing ' : '') + (highlight ? 'best-card' : '')}
      data-deal-at={at ?? 0}
      style={
        {
          '--deal-x': fromX + 'px',
          '--deal-y': fromY + 'px',
          animationDelay: timing.delay + 's',
        } as React.CSSProperties
      }
    >
      <Card value={value} small={small} />
    </span>
  );
}
export function Table({
  user,
  logout,
  changePassword,
  expired,
}: {
  user: User;
  logout: () => void;
  changePassword: () => void;
  expired: () => void;
}) {
  const [state, setState] = useState<State | null>(null),
    [tableSize, setTableSize] = useState({ width: 1000, height: 550 }),
    [connected, setConnected] = useState(false),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [buy, setBuy] = useState(false),
    [reduce, setReduce] = useState(false),
    [reduceAmount, setReduceAmount] = useState(''),
    [logOpen, setLogOpen] = useState(false),
    [buyAmount, setBuyAmount] = useState('200'),
    [tick, setTick] = useState(Date.now()),
    [panel, setPanel] = useState<'history' | 'standings' | 'avatar' | null>(null),
    [ledgerOpen, setLedgerOpen] = useState(false),
    [retry, setRetry] = useState<any>(null),
    [menu, setMenu] = useState(false);
  const stateRef = useRef<State | null>(null),
    socket = useRef<WebSocket | null>(null),
    clockOffset = useRef(0),
    busyRef = useRef(false),
    buyShown = useRef(false),
    epoch = useRef(0),
    version = useRef(-1);
  const apply = useCallback((d: State) => {
    if (d.version < version.current) return;
    if (stateRef.current && stateRef.current.resetVersion !== d.resetVersion) {
      setPanel(null);
      setLedgerOpen(false);
      setSeatDetail(null);
      setBuy(false);
      setReduce(false);
      setRetry(null);
      setError('');
      setReceipt('牌桌已重置，请重新入座');
    }
    version.current = d.version;
    epoch.current = d.me.connectionEpoch;
    stateRef.current = d;
    setState(d);
    clockOffset.current = d.serverTime * 1000 - Date.now();
    if (
      !buyShown.current &&
      d.me.balance === '0' &&
      d.me.inRoom &&
      !(d.phase === 'PLAYING' && d.hand?.players[d.me.id] && !d.hand.players[d.me.id].folded)
    ) {
      buyShown.current = true;
      setBuyAmount(d.config.minBuyIn);
      setBuy(true);
    }
  }, []);
  useEffect(() => {
    let stopped = false,
      timer: ReturnType<typeof setTimeout>;
    const connect = () => {
      const ws = new WebSocket(
        (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/room',
      );
      socket.current = ws;
      ws.onmessage = (e) => {
        const d = JSON.parse(e.data);
        if (d.type === 'PING') {
          ws.send(JSON.stringify({ type: 'PONG' }));
          clockOffset.current = d.serverTime * 1000 - Date.now();
          return;
        }
        if (d.type === 'SESSION_REVOKED') {
          setError(d.payload.message);
          return;
        }
        if (d.payload?.me) {
          apply(d.payload);
          setConnected(true);
        }
      };
      ws.onclose = (e) => {
        setConnected(false);
        if (stopped) return;
        if (e.code === 4001) {
          setError('牌桌已在另一个窗口打开。请关闭旧窗口。');
          return;
        }
        if (e.code === 4401) {
          api('/auth/me')
            .then(() => setError('连接被拒绝，请刷新页面'))
            .catch(() => expired());
          return;
        }
        timer = setTimeout(connect, 1800);
      };
    };
    connect();
    const interval = setInterval(() => setTick(Date.now()), 250);
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(interval);
      socket.current?.close();
    };
  }, [apply, expired]);
  useEffect(() => {
    const viewport = document.querySelector('.table-viewport');
    if (!viewport) return;
    const update = () => {
      const r = viewport.getBoundingClientRect();
      setTableSize((old) =>
        old.width === r.width && old.height === r.height ? old : { width: r.width, height: r.height },
      );
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(viewport);
    return () => observer.disconnect();
  }, [!!state, state?.me?.inRoom]);
  async function sync() {
    try {
      apply(await api('/room/state'));
    } catch {
      setError('牌桌同步失败，请刷新查看最新状态。');
    }
  }
  async function sendRaw(body: any) {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    setError('');
    try {
      await api('/room/commands', 'POST', body);
      setRetry(null);
      await sync();
      return true;
    } catch (e) {
      if (e instanceof ApiError) {
        setRetry(null);
        setError(e.code === 'STALE_CONNECTION' ? '原请求未执行，请核对牌桌后重新操作。' : e.message);
        if (['STATE_CONFLICT', 'STALE_TURN', 'BALANCE_CONFLICT', 'STALE_CONNECTION'].includes(e.code))
          await sync();
      } else {
        setRetry(body);
        setError('网络请求未确认。请用原请求重试，避免重复提交。');
      }
      return false;
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }
  async function cmd(command: string, payload: any = {}) {
    const s = stateRef.current;
    if (!s || !connected) return false;
    const requestId = cryptoId();
    if (command === 'ACT' && state?.hand?.turnToken !== s.hand?.turnToken) {
      setError('回合已变化，请重新确认操作。');
      return false;
    }
    return sendRaw({
      requestId,
      command,
      expectedVersion: s.version,
      connectionEpoch: epoch.current,
      handId: s.hand?.id,
      expectedBalanceVersion: ['BUY_IN', 'REDUCE_CHIPS'].includes(command)
        ? s.me.balanceVersion
        : undefined,
      payload: command === 'ACT' ? { ...payload, turnToken: s.hand?.turnToken } : payload,
    });
  }
  const [seatDetail, setSeatDetail] = useState<string | null>(null);
  const [receipt, setReceipt] = useState('');
  useEffect(() => {
    if (!receipt) return;
    const timeout = window.setTimeout(() => setReceipt(''), 4500);
    return () => window.clearTimeout(timeout);
  }, [receipt]);
  const now = (Math.max(tick, Date.now()) + clockOffset.current) / 1000;
  const live =
    state?.me.inRoom && state.phase === 'PLAYING' && !state.maintenance && now >= state.recoveryUntil;
  const turn =
    live &&
    state.hand?.actor === user.id &&
    now >= state.hand.actionStartsAt &&
    now < state.hand.actionDeadline
      ? state.hand.turnToken
      : null;
  const feedback = useTableFeedback(state?.hand, !!(connected && state?.me.inRoom), turn, now);
  if (!state)
    return (
      <div className="loading">
        <span className="brand">♠ 同桌</span>
        <p>{error || '正在同步牌桌…'}</p>
        <button onClick={logout}>退出登录</button>
      </div>
    );
  const s = state,
    h = s.hand,
    mySeat = s.seats.find((x: any) => x.userId === user.id),
    myPlayer = h?.players[user.id],
    participating = s.phase === 'PLAYING' && !!myPlayer;
  const legal = h?.legalActions ?? {
    actions: [],
    toCall: '0',
    minRaiseTo: '0',
    maxRaiseTo: '0',
    raiseAllowed: false,
  };
  const dealing = now < Math.max(h?.dealUntil ?? 0, h?.boardUntil ?? 0);
  const myTurn = !!turn && connected;
  const buyBlocked = participating && !myPlayer.folded;
  const voting = h?.status === 'VOTING',
    running = h?.status === 'RUNOUT';
  const result = s.phase === 'RESULT' && h?.status === 'SETTLED';
  const potAmount = result
    ? h.pots.reduce((sum: bigint, p: { amount: string }) => sum + BigInt(p.amount), 0n)
    : BigInt(h?.pot ?? 0);
  const payoutAt = h?.resultStartedAt;
  const boards: string[][] = [h?.board ?? []];
  if (h?.secondBoard) boards.push(h.secondBoard);
  const names = (uid: string) =>
    s.seats.find((seat: any) => seat.userId === uid)?.nickname ?? h?.players[uid]?.seat + '号位';
  const rotation = result
    ? (h.dealOrder ?? []).filter((id: string) => h.players[id]?.showdown?.length)
    : [];
  const page = Math.max(
    0,
    Math.min(rotation.length * boards.length - 1, Math.floor((now - (h?.resultStartedAt ?? now)) / 2)),
  );
  const focusId = rotation.length ? rotation[page % rotation.length] : null;
  const focusBoard = rotation.length ? Math.floor(page / rotation.length) : 0;
  const best = focusId ? h.players[focusId].showdown[focusBoard] : null;
  const selected = s.seats.find((seat: any) => seat.userId === seatDetail);
  const remaining = (deadline: number | null) => (deadline ? Math.max(0, Math.ceil(deadline - now)) : 0);
  const blocked = busy || !connected || now < s.recoveryUntil || !!s.maintenance;
  const occupied = s.seats as any[];
  const maxSeats = s.config.maxSeats as number;
  const handPlayers = (
    (s.phase === 'PLAYING' || s.phase === 'RESULT') && h ? Object.values(h.players) : []
  ) as any[];
  const activeSeats = seatSlots(maxSeats, occupied, handPlayers);
  const ownSeatNo = mySeat?.seatNo ?? handPlayers.find((p) => p.id === user.id)?.seat ?? 1;
  const layout = fitTable(tableSize.width, tableSize.height, maxSeats);
  const position = (seatNo: number) => seatPosition(layout, seatNo, ownSeatNo, maxSeats);
  const denseSeats = maxSeats >= 9 && tableSize.width <= 600;
  const present = occupied.filter((seat) => !seat.awayUntil);
  const readyBlockers = present.filter((x) => !x.ready);
  const readyText = s.paused
    ? '房主已暂停下一手'
    : s.phase === 'STARTING'
      ? `${remaining(s.deadline)} 秒后发牌`
      : present.length < 2
        ? '至少 2 人入座并准备后开始'
        : readyBlockers.length
          ? `等待 ${readyBlockers.map((x) => x.seatNo + '号位' + (x.readyDeadline ? ' ' + remaining(x.readyDeadline) + '秒' : '')).join('、')} 准备`
          : '所有玩家已准备';
  async function buyIn(e: React.FormEvent) {
    e.preventDefault();
    if (await cmd('BUY_IN', { amount: buyAmount })) {
      setBuy(false);
      setReceipt('已补 ' + fmt(buyAmount) + (participating ? ' · 下一手可用' : ''));
    }
  }
  async function reduceChips(e: React.FormEvent) {
    e.preventDefault();
    if (await cmd('REDUCE_CHIPS', { amount: reduceAmount })) setReduce(false);
  }
  return (
    <div className="app" data-room-version={s.version} data-self-balance={s.me.balance}>
      <header className="topbar">
        <a href="/" className="brand">
          ♠ <span>同桌</span>
          <small>私人牌桌</small>
        </a>
        <span className="room-label">
          <i />
          好友房 · 无上限德州扑克
        </span>
        <div className="top-right">
          <span className={'connection ' + (connected ? '' : 'offline')}>
            <i />
            {connected ? '实时连接' : '正在重连'}
          </span>
          <button
            onClick={() => {
              setBuyAmount(s.config.minBuyIn);
              setBuy(true);
            }}
            disabled={buyBlocked}
          >
            ＋ 补码
          </button>
          <button
            className="reduce-trigger"
            disabled={participating || BigInt(s.me.balance) === 0n}
            onClick={() => {
              setError('');
              setReduceAmount('');
              setReduce(true);
            }}
          >
            − 减码
          </button>
          {user.role === 'admin' && (
            <a className="button admin-link" target="_blank" href="/admin">
              管理台 ↗
            </a>
          )}
          <button className="user-button" onClick={() => setMenu(!menu)}>
            {s.me.nickname}
            <Avatar player={s.me} />
          </button>
          {menu && (
            <div className="dropdown">
              <button
                onClick={() => {
                  setMenu(false);
                  setPanel('avatar');
                }}
              >
                个性化头像
              </button>
              <button
                onClick={() => {
                  setMenu(false);
                  setPanel('standings');
                }}
              >
                好友战绩
              </button>
              <button onClick={feedback.toggleSound}>牌桌音效 · {feedback.sound ? '开' : '关'}</button>
              <button onClick={feedback.toggleNotify}>
                系统回合通知 · {feedback.notify ? '开' : '关'}
              </button>
              {feedback.message && <small role="status">{feedback.message}</small>}
              <button onClick={changePassword}>修改密码</button>
              <button
                onClick={() => {
                  setMenu(false);
                  setLedgerOpen(true);
                }}
              >
                我的筹码流水
              </button>
              <button onClick={logout}>退出登录</button>
            </div>
          )}
        </div>
      </header>
      <div className={'notice ' + (myTurn ? 'turn-notice' : '')} role="status">
        {myTurn
          ? '轮到你行动 · ' + (BigInt(legal.toCall) > 0n ? '需跟注 ' + fmt(legal.toCall) : '可以过牌')
          : '观战仅显示已公开的手牌'}
        <span>{myTurn ? '请在倒计时结束前选择操作' : '虚拟娱乐筹码，无需支付'}</span>
      </div>
      {(!connected || s.recoveryUntil > now || s.maintenance) && (
        <div className="status-banner">
          {s.maintenance
            ? '维护中：' + s.maintenance
            : s.recoveryUntil > now
              ? `服务恢复中，等待玩家重连 · ${remaining(s.recoveryUntil)} 秒`
              : '连接中断，正在自动重连。所有游戏操作暂不可用。'}
        </div>
      )}
      {receipt && !error && (
        <div className="toast receipt" role="status">
          {receipt}{' '}
          <button className="x-inline" onClick={() => setReceipt('')}>
            ×
          </button>
        </div>
      )}
      {error && (
        <div className="error toast" role="alert">
          {error}{' '}
          {retry && (
            <button disabled={blocked} onClick={() => sendRaw(retry)}>
              使用原请求重试
            </button>
          )}
          <button className="x-inline" onClick={() => setError('')}>
            ×
          </button>
        </div>
      )}
      {!s.me.inRoom ? (
        <div className="reenter">
          <div className="brand">♠</div>
          <h1>已退出房间</h1>
          <p>筹码已保留。下一次相聚，随时入座。</p>
          <button className="primary" disabled={blocked} onClick={() => cmd('ENTER_ROOM')}>
            重新进入房间
          </button>
          <button onClick={logout}>退出登录</button>
        </div>
      ) : (
        <>
          <main className="game-content">
            <div className="room-heading">
              <div>
                <span className="eyebrow">THE FRIENDS TABLE</span>
                <h1>今晚，同桌。</h1>
              </div>
              <div className="room-meta">
                <span>{s.onlineCount} 人在线</span>
                <span>{s.spectatorCount} 人观战</span>
                <button className="text-button" onClick={() => setPanel('history')}>
                  手牌记录 ↗
                </button>
              </div>
            </div>
            <div className="table-viewport">
              <div
                className={'fit-stage seats-' + activeSeats.length + (denseSeats ? ' dense-seats' : '')}
                style={
                  {
                    '--board-card-width': layout.cardWidth + 'px',
                    '--center-scale': layout.centerScale,
                    '--center-width': layout.centerWidth + 'px',
                    '--fitted-center-width': Math.floor(layout.centerWidth * layout.centerScale) + 'px',
                    '--center-height': layout.centerHeight + 'px',
                  } as React.CSSProperties
                }
              >
                <div className="felt">
                  <div className="felt-inner" />
                  <span className="felt-wordmark">
                    同 桌 <small>FRIENDS HOLD’EM</small>
                  </span>
                </div>
                <div className="table-center">
                  <div className="hand-meta">
                    {h ? `第 ${s.sequence} 手` : '等待第一手'}
                    <span>
                      {(h && s.phase !== 'WAITING' ? Object.keys(h.players).length : present.length) ===
                      2
                        ? '两人局 · 仅大盲 ' + fmt(s.config.bigBlind)
                        : '盲注 ' + fmt(s.config.smallBlind) + ' / ' + fmt(s.config.bigBlind)}
                    </span>
                    <b>{stages[s.phase === 'PLAYING' ? h?.status : s.phase]}</b>
                  </div>
                  <div className="pot-label">{s.phase === 'RESULT' ? '本手已分配' : '底池总额'}</div>
                  <div className="pot-total">
                    <PotChips amount={potAmount} collected={result && now >= payoutAt + 0.2} />{' '}
                    {fmt(potAmount)}
                  </div>
                  {now >= (h?.cutStartedAt ?? Infinity) && now < h.dealStartedAt && (
                    <div className="dealer-cut" role="status">
                      <i />
                      <i />
                      荷官切牌
                    </div>
                  )}
                  <div className={'board-group ' + (boards.length === 2 ? 'two-boards' : '')}>
                    {boards.map((board, bi) => (
                      <div className="board-row" key={bi}>
                        {boards.length === 2 && <b>第{bi === 0 ? '一' : '二'}套</b>}
                        <div className="board">
                          {Array.from({ length: 5 }, (_, i) => (
                            <DealtCard
                              key={h?.id + '-' + bi + '-' + i + '-' + !!board[i]}
                              value={board[i]}
                              empty={!board[i]}
                              highlight={bi === focusBoard && best?.cards.includes(board[i])}
                              at={(bi === 0 ? h?.boardDealtAt : h?.secondBoardDealtAt)?.[i]}
                              now={now}
                              fromX={-i * 35}
                            />
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                  {boards.length === 2 && h.sharedCount > 0 && (
                    <small>两套共用前 {h.sharedCount} 张</small>
                  )}
                  <p className="table-status">
                    {s.phase === 'WAITING' || s.phase === 'STARTING'
                      ? readyText
                      : result
                        ? best
                          ? names(focusId) + ' · ' + best.name
                          : '本手已结算'
                        : voting
                          ? '全下投票 · ' + h.vote.cast + '/' + h.vote.eligible
                          : running
                            ? null
                            : dealing
                              ? '正在发牌'
                              : myTurn
                                ? '轮到你行动'
                                : h?.actor
                                  ? '等待 ' + names(h.actor) + ' 行动'
                                  : '等待下一手'}
                  </p>
                </div>
                {result &&
                  payoutAt &&
                  Object.values(h.players).map(
                    (p: any) =>
                      BigInt(p.payout) > 0n && (
                        <ChipPayout
                          key={h.id + '-' + p.id}
                          seat={p.seat}
                          amount={BigInt(p.payout)}
                          at={payoutAt}
                          now={now}
                          width={tableSize.width}
                          height={tableSize.height}
                        />
                      ),
                  )}
                {activeSeats.map((a: any) => {
                  const seat = occupied.find((x) => x.seatNo === a.seatNo),
                    p = handPlayers.length ? h?.players[a.userId] : null,
                    isSelf = a.userId === user.id,
                    isActor = h?.actor === a.userId && s.phase === 'PLAYING';
                  const status = seat?.awayUntil
                    ? '暂离 ' + remaining(seat.awayUntil) + '秒'
                    : result && p
                      ? netLabel(p.net)
                      : !seat?.online
                        ? '离线'
                        : s.phase === 'PLAYING' && p
                          ? p.folded
                            ? '已弃牌'
                            : p.stack === '0'
                              ? '全下'
                              : isActor
                                ? '行动 ' + remaining(h.actionDeadline) + '秒'
                                : p.lastAction +
                                    (denseSeats && BigInt(p.street) > 0n ? ' ' + fmt(p.street) : '') ||
                                  '等待行动'
                          : seat?.ready
                            ? '✓ 已准备'
                            : `待准备 ${remaining(seat?.readyDeadline)}秒`;
                  const scale = denseSeats ? 1 : layout.innerScale;
                  const point = position(a.seatNo);
                  let width = layout.seatWidth;
                  if (denseSeats) {
                    const gaps = layout.points
                      .filter(
                        (other) =>
                          Math.abs(other.y - point.top) < layout.seatHeight + 3 &&
                          Math.abs(other.x - point.left) > 1,
                      )
                      .map((other) => Math.abs(other.x - point.left) - 4);
                    width = Math.max(
                      width,
                      Math.min(94, 2 * Math.min(point.left, tableSize.width - point.left) - 4, ...gaps),
                    );
                  }
                  const cardWidth = denseSeats
                    ? Math.max(11, Math.min(30, (width - 10) / 2, (layout.seatHeight - 36) / 1.37))
                    : Math.max(
                        18,
                        Math.min(
                          isSelf ? 47 : 40,
                          (layout.seatWidth / scale) * 0.27,
                          ((layout.seatHeight / scale) * 0.46 - 4) / 1.37,
                        ),
                      );
                  return (
                    <div
                      className={
                        'fit-seat ' +
                        (!a.userId ? 'vacant ' : '') +
                        (isSelf ? 'is-self ' : '') +
                        (isActor ? 'is-acting ' : '') +
                        (p?.folded ? 'is-folded ' : '') +
                        (focusId === a.userId ? 'showdown-focus ' : '') +
                        (result && p && BigInt(p.payout) > 0n ? 'won-pot' : '')
                      }
                      data-seat={a.seatNo}
                      data-user-id={a.userId}
                      key={a.seatNo}
                      style={{ ...point, width, height: layout.seatHeight }}
                    >
                      <div
                        className="fit-seat-inner"
                        style={
                          {
                            width: width / scale,
                            height: layout.seatHeight / scale,
                            transform: `scale(${scale})`,
                            '--seat-card-w': cardWidth + 'px',
                          } as React.CSSProperties
                        }
                      >
                        {!a.userId ? (
                          <button
                            disabled={blocked}
                            onClick={() => cmd('TAKE_SEAT', { seatNo: a.seatNo })}
                          >
                            ＋<span>{a.seatNo}号空座</span>
                          </button>
                        ) : (
                          <>
                            <button
                              className="fit-seat-title seat-detail-button"
                              aria-label={'查看' + (seat?.nickname ?? a.seatNo + '号位') + '详情'}
                              onClick={() => setSeatDetail(a.userId)}
                            >
                              <span>{a.seatNo}</span>
                              <Avatar player={seat} className="fit-avatar" />
                              <strong title={seat?.nickname}>
                                {seat?.nickname ?? '已离场'}
                                {isSelf ? ' · 你' : ''}
                              </strong>
                              <div className="fit-badges">
                                {h?.button === a.seatNo && <b>D</b>}
                                {h?.sbSeat === a.seatNo && <b>SB</b>}
                                {h?.bbSeat === a.seatNo && <b>BB</b>}
                              </div>
                            </button>
                            <div className="fit-finance">
                              <div
                                className="fit-bank"
                                title={'剩余筹码 ' + fmt(seat?.balance ?? p?.stack)}
                              >
                                <span className="chip-icon seat-chip" aria-hidden="true" />
                                <span className="bank-amount">{fmt(seat?.balance ?? p?.stack)}</span>
                              </div>
                              <Profit value={seat?.profit ?? (isSelf ? s.me.profit : '0')} />
                            </div>
                            <div className="fit-seat-game">
                              <div className="fit-hole">
                                {p ? (
                                  p.hole.map((c: string | null, j: number) => (
                                    <DealtCard
                                      value={c}
                                      small
                                      highlight={focusId === a.userId && best?.cards.includes(c)}
                                      key={h.id + '-' + a.userId + '-' + j}
                                      at={
                                        h.dealStartedAt === undefined
                                          ? undefined
                                          : h.dealStartedAt +
                                            ((h.dealOrder?.indexOf(a.userId) ?? 0) +
                                              j * Object.keys(h.players).length) *
                                              (h.dealInterval ?? 0.16)
                                      }
                                      now={now}
                                      fromX={(tableSize.width / 2 - position(a.seatNo).left) / scale}
                                      fromY={(tableSize.height / 2 - position(a.seatNo).top) / scale}
                                    />
                                  ))
                                ) : (
                                  <span className="muted">等待发牌</span>
                                )}
                              </div>
                              <div className="round-bet" title={'本轮下注 ' + fmt(p?.street)}>
                                <span>本轮</span>
                                <b
                                  style={{
                                    fontSize: Math.min(
                                      denseSeats ? (layout.seatHeight / scale - 6) * 0.18 : 25,
                                      Math.max(
                                        6,
                                        (denseSeats
                                          ? layout.seatWidth / scale - 22
                                          : (layout.seatWidth / scale) * 0.3) /
                                          (fmt(p?.street).length * 0.65),
                                      ),
                                    ),
                                  }}
                                >
                                  {fmt(p?.street)}
                                </b>
                              </div>
                            </div>
                            <div className="fit-status" title={status}>
                              {status}
                            </div>
                            {isActor && !isSelf && (
                              <TurnClock
                                deadline={h.actionDeadline}
                                duration={h.actionTimeoutSeconds ?? s.config.actionTimeoutSeconds}
                                now={now}
                                compact
                              />
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </main>
          <aside className={'activity-sidebar ' + (logOpen ? 'expanded' : '')} aria-label="牌局动态">
            <button
              className="activity-toggle"
              onClick={() => setLogOpen(!logOpen)}
              aria-expanded={logOpen}
              aria-controls="activity-content"
              aria-label={logOpen ? '收起牌局动态' : '展开牌局动态'}
            >
              {logOpen ? (
                '收起 ›'
              ) : (
                <>
                  <span aria-hidden="true">‹</span>
                  <span className="activity-label">牌局动态</span>
                </>
              )}
            </button>
            {logOpen && (
              <div id="activity-content">
                <h2>
                  牌局动态 <small>最近 50 条</small>
                </h2>
                <div className="activity-entries">
                  {s.logs.length ? (
                    s.logs
                      .slice()
                      .reverse()
                      .map((x: string, i: number) => <p key={i}>{x}</p>)
                  ) : (
                    <p>欢迎来到同桌。点击空座，准备开始。</p>
                  )}
                </div>
              </div>
            )}
          </aside>
          <ActionDock
            key={h?.turnToken ?? h?.id ?? 'idle'}
            state={s}
            now={now}
            myTurn={myTurn}
            blocked={blocked}
            cmd={cmd}
            readyText={readyText}
            focusId={focusId}
            focusBoard={focusBoard}
            names={names}
          />
        </>
      )}
      {selected && (
        <Modal
          title={selected.seatNo + '号位 · ' + selected.nickname}
          onClose={() => setSeatDetail(null)}
        >
          <Avatar player={selected} className="large-avatar" />
          <p>
            剩余筹码 <b>{fmt(selected.balance)}</b>
          </p>
          <Profit value={selected.profit} />
          {h?.players[selected.userId] && (
            <>
              <p>本轮投入 {fmt(h.players[selected.userId].street)}</p>
              <div className="cards">
                {h.players[selected.userId].hole.map((c: string | null, i: number) => (
                  <Card key={i} value={c} />
                ))}
              </div>
              {result && <p>{netLabel(h.players[selected.userId].net)}</p>}
            </>
          )}
        </Modal>
      )}
      {buy && (
        <Modal title="补充虚拟筹码" onClose={() => setBuy(false)}>
          <p className="muted">
            当前余额 <b>{fmt(s.me.balance)}</b>
          </p>
          <form onSubmit={buyIn}>
            <label>
              本次买入数量
              <input
                inputMode="numeric"
                maxLength={19}
                value={buyAmount}
                onChange={(e) => setBuyAmount(e.target.value)}
                aria-label="买入数量"
              />
            </label>
            <p className="fine">虚拟娱乐筹码，无需支付。每次至少 {fmt(s.config.minBuyIn)}。</p>
            {buyBlocked && <p className="error">仍在争池，弃牌或结算后可补码。</p>}
            {error && <p className="error">{error}</p>}
            <button
              className="primary wide"
              disabled={
                blocked ||
                buyBlocked ||
                !integer(buyAmount) ||
                BigInt(buyAmount) < BigInt(s.config.minBuyIn) ||
                BigInt(buyAmount) + BigInt(s.me.balance) > 1000000000n
              }
            >
              确认买入
            </button>
            <button type="button" className="text-button wide" onClick={() => setBuy(false)}>
              暂不买入，继续观战
            </button>
          </form>
        </Modal>
      )}
      {reduce && (
        <Modal title="减少自己的筹码" onClose={() => setReduce(false)}>
          <form onSubmit={reduceChips}>
            <p>
              当前余额 <b>{fmt(s.me.balance)}</b>
            </p>
            <label>
              减少数量
              <input
                inputMode="numeric"
                maxLength={19}
                value={reduceAmount}
                onChange={(e) => setReduceAmount(e.target.value)}
                required
                aria-label="减少数量"
              />
            </label>
            <div className="reduce-shortcuts">
              {[100, 500, 1000].map((n) => (
                <button
                  type="button"
                  key={n}
                  disabled={BigInt(n) > BigInt(s.me.balance)}
                  onClick={() => setReduceAmount(String(n))}
                >
                  {fmt(n)}
                </button>
              ))}
              <button type="button" onClick={() => setReduceAmount(s.me.balance)}>
                全部减去
              </button>
            </div>
            <p className="balance-preview">
              操作后余额{' '}
              <strong>
                {integer(reduceAmount) && BigInt(reduceAmount) <= BigInt(s.me.balance)
                  ? fmt(BigInt(s.me.balance) - BigInt(reduceAmount))
                  : '—'}
              </strong>
            </p>
            <p className="fine">仅减少自己的虚拟筹码，操作会记录流水，无需支付。本手结束前不能减码。</p>
            {error && <p className="error">{error}</p>}
            <button
              className="primary wide"
              disabled={
                blocked ||
                participating ||
                !integer(reduceAmount) ||
                BigInt(reduceAmount) === 0n ||
                BigInt(reduceAmount) > BigInt(s.me.balance)
              }
            >
              确认减码
            </button>
          </form>
        </Modal>
      )}
      {panel === 'history' && <HandHistory onClose={() => setPanel(null)} />}
      {panel === 'standings' && <Standings onClose={() => setPanel(null)} />}
      {panel === 'avatar' && <AvatarPicker player={s.me} onClose={() => setPanel(null)} />}
      {ledgerOpen && (
        <Modal title="我的筹码流水" onClose={() => setLedgerOpen(false)}>
          <PersonalLedger fetchPage={fetchLedgerPage} />
        </Modal>
      )}
    </div>
  );
}
