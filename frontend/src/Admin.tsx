import React, { useState, useRef, useEffect } from 'react';
import { api, cryptoId } from './api';
import { fmt, integer, stages, type User } from './model';
import { Modal, Profit } from './shared';
import { ledgerLabel, ledgerReason } from './PersonalLedger';
import { Avatar } from './Avatar';
export function Admin({ user, logout }: { user: User; logout: () => void }) {
  const [users, setUsers] = useState<any[]>([]),
    [room, setRoom] = useState<any>(null),
    [query, setQuery] = useState(''),
    [error, setError] = useState(''),
    [message, setMessage] = useState(''),
    [tab, setTab] = useState('users'),
    [create, setCreate] = useState(false),
    [selected, setSelected] = useState<any>(null),
    [operation, setOperation] = useState(''),
    [value, setValue] = useState(''),
    [reason, setReason] = useState(''),
    [mode, setMode] = useState('ADD'),
    [newName, setNewName] = useState(''),
    [newNick, setNewNick] = useState(''),
    [newPw, setNewPw] = useState(''),
    [busy, setBusy] = useState(false),
    [rows, setRows] = useState<any[]>([]),
    [config, setConfig] = useState<any>(null),
    [userFilter, setUserFilter] = useState(''),
    [handFilter, setHandFilter] = useState(''),
    [page, setPage] = useState(1),
    [bulk, setBulk] = useState<any>(null),
    [bulkAmount, setBulkAmount] = useState(''),
    [resetProfit, setResetProfit] = useState(false);
  const [reset, setReset] = useState<{
    expectedVersion: number;
    requestId: string;
    sequence: number;
  } | null>(null);
  const [confirmation, setConfirmation] = useState('');
  const busyRef = useRef(false),
    chipRequest = useRef<any>(null),
    bulkRequest = useRef<any>(null),
    resetRequest = useRef<string | null>(null);
  async function refresh() {
    try {
      const [u, r] = await Promise.all([
        api('/admin/users?search=' + encodeURIComponent(query) + '&page=' + page),
        api('/admin/room'),
      ]);
      setUsers(u);
      setRoom(r);
      setConfig((current: any) => current ?? r.config);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [query, page]);
  async function run(fn: () => Promise<unknown>, successMessage = '操作成功') {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await fn();
      setMessage(successMessage);
      await refresh();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }
  async function switchTab(t: string) {
    setTab(t);
    setPage(1);
    setError('');
    if (t === 'ledger') setRows(await api('/admin/ledger'));
    if (t === 'audit') setRows(await api('/admin/audit'));
    if (t === 'config') {
      const r = await api('/admin/room');
      setRoom(r);
      setConfig(r.config);
    }
  }
  async function submitCreate(e: React.FormEvent) {
    e.preventDefault();
    if (
      await run(() =>
        api('/admin/users', 'POST', {
          username: newName,
          nickname: newNick || newName,
          password: newPw,
        }),
      )
    ) {
      setCreate(false);
      setNewName('');
      setNewNick('');
      setNewPw('');
    }
  }
  function select(u: any, op: string) {
    setSelected(u);
    setOperation(op);
    setValue(op === 'nickname' ? u.nickname : '');
    setReason('');
    setMode('ADD');
    setError('');
    chipRequest.current = null;
  }
  async function submitEdit(e: React.FormEvent) {
    e.preventDefault();
    let success = false;
    if (operation === 'chips')
      success = !!(await run(async () => {
        const body = {
          mode,
          amount: value,
          reason,
          requestId: chipRequest.current?.requestId ?? cryptoId(),
          expectedBalanceVersion: selected.balanceVersion,
        };
        chipRequest.current = body;
        await api('/admin/users/' + selected.id + '/chips', 'POST', body);
      }));
    else if (operation === 'password')
      success = !!(await run(() =>
        api('/admin/users/' + selected.id + '/reset-password', 'POST', { password: value }),
      ));
    else success = !!(await run(() => api('/admin/users/' + selected.id, 'PATCH', { nickname: value })));
    if (success) setSelected(null);
  }
  async function openBulk() {
    setError('');
    bulkRequest.current = null;
    setBulkAmount('');
    await run(async () => setBulk(await api('/admin/chips/bulk-preview')), '');
  }
  async function refreshBulk() {
    if (await run(async () => setBulk(await api('/admin/chips/bulk-preview')), ''))
      bulkRequest.current = null;
  }
  async function submitBulk(e: React.FormEvent) {
    e.preventDefault();
    if (!bulk) return;
    const success = await run(
      async () => {
        const body = bulkRequest.current ?? {
          amount: bulkAmount,
          requestId: cryptoId(),
          expectedBalances: Object.fromEntries(bulk.users.map((u: any) => [u.id, u.balanceVersion])),
        };
        bulkRequest.current = body;
        await api('/admin/chips/bulk-set', 'POST', body);
      },
      `已将 ${bulk.users.length} 个账号的筹码统一设为 ${fmt(bulkAmount)}`,
    );
    if (success) setBulk(null);
  }
  const configLabels: Record<string, string> = {
    smallBlind: '小盲',
    bigBlind: '大盲（小盲 × 2）',
    minBuyIn: '最低买入（至少20倍大盲）',
    actionTimeoutSeconds: '行动时限（秒）',
    readyTimeoutSeconds: '准备时限（秒）',
    resultDisplaySeconds: '结算展示（秒）',
    startCountdownSeconds: '开局倒计时（秒）',
    maxSeats: '座位数（2～12）',
  };
  const preview =
    selected && operation === 'chips' && integer(value)
      ? mode === 'SET'
        ? BigInt(value)
        : mode === 'ADD'
          ? BigInt(selected.balance) + BigInt(value)
          : BigInt(selected.balance) - BigInt(value)
      : null;
  return (
    <div className="admin">
      <header className="topbar">
        <a className="brand" href="/">
          ♠ 同桌 <small>管理台</small>
        </a>
        <div className="top-right">
          <a href="/" className="button">
            返回牌桌
          </a>
          <span>{user.nickname}</span>
          <button onClick={logout}>退出登录</button>
        </div>
      </header>
      <main>
        <div className="admin-heading">
          <div>
            <span className="eyebrow">TABLE CONTROL</span>
            <h1>牌桌管理</h1>
            <p className="muted">账号、筹码与房间，一处掌握。</p>
          </div>
          <div className="admin-heading-actions">
            <button
              className="bulk-trigger"
              disabled={busy || room?.phase === 'PLAYING'}
              onClick={openBulk}
            >
              统一设置所有人筹码
            </button>
            <button
              className="primary"
              onClick={() => {
                setError('');
                setCreate(true);
              }}
            >
              ＋ 创建玩家
            </button>
          </div>
        </div>
        {room && (
          <div className="stats">
            <div>
              <span>房间状态</span>
              <b>{stages[room.phase]}</b>
            </div>
            <div>
              <span>在线成员</span>
              <b>
                {room.onlineCount} <small>人</small>
              </b>
            </div>
            <div>
              <span>下一手</span>
              <b>{room.paused ? '已暂停' : '允许开局'}</b>
            </div>
            <div>
              <span>数据库</span>
              <b className="positive">正常</b>
            </div>
          </div>
        )}
        <nav className="tabs">
          {[
            ['users', '玩家账号'],
            ['ledger', '筹码流水'],
            ['audit', '管理日志'],
            ['config', '房间配置'],
          ].map(([id, label]) => (
            <button
              key={id}
              className={tab === id ? 'active' : ''}
              onClick={() => switchTab(id).catch((e) => setError(e.message))}
            >
              {label}
            </button>
          ))}
        </nav>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {message && <p className="success">{message}</p>}
        {tab === 'users' && (
          <section className="admin-card">
            <div className="list-toolbar">
              <h2>玩家列表</h2>
              <div className="user-batch-actions">
                <button className="bulk-trigger" disabled={busy} onClick={openBulk}>
                  同步所有人筹码
                </button>
                <button
                  disabled={busy}
                  onClick={() => {
                    setError('');
                    resetRequest.current = null;
                    setResetProfit(true);
                  }}
                >
                  清零所有人盈亏
                </button>
              </div>
              <input
                placeholder="搜索用户名或昵称"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <div className="table-overflow">
              <table>
                <thead>
                  <tr>
                    <th>玩家</th>
                    <th>状态 / 座位</th>
                    <th>筹码余额</th>
                    <th>累计盈亏</th>
                    <th>创建时间</th>
                    <th>管理操作</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td>
                        <Avatar player={u} /> <b>{u.nickname}</b>
                        <small>
                          {u.username} {u.role === 'admin' ? '· 管理员' : ''}
                        </small>
                      </td>
                      <td>
                        <span className={u.disabled ? 'negative' : u.online ? 'positive' : 'muted'}>
                          {u.disabled ? '已禁用' : u.online ? '在线' : '离线'}
                        </span>
                        <small>
                          {u.seat
                            ? u.seat + '号位 · ' + (u.participating ? '本手参与' : '等待准备')
                            : '观战 / 未入座'}
                        </small>
                      </td>
                      <td className="balance-cell">{fmt(u.balance)}</td>
                      <td>
                        <Profit value={u.profit} />
                      </td>
                      <td>{new Date(u.createdAt).toLocaleString()}</td>
                      <td className="row-actions">
                        <button onClick={() => select(u, 'chips')}>筹码</button>
                        <button onClick={() => select(u, 'nickname')}>昵称</button>
                        <button onClick={() => select(u, 'password')}>重置密码</button>
                        {u.role !== 'admin' && (
                          <>
                            <button
                              disabled={busy}
                              onClick={() => {
                                if (
                                  confirm(
                                    `确定${u.disabled ? '启用' : '禁用'} ${u.nickname}？禁用将撤销登录。`,
                                  )
                                )
                                  run(() =>
                                    api('/admin/users/' + u.id, 'PATCH', { disabled: !u.disabled }),
                                  );
                              }}
                            >
                              {u.disabled ? '启用' : '禁用'}
                            </button>
                            <button
                              className="danger-text"
                              disabled={busy}
                              onClick={() => {
                                if (
                                  confirm(`确定删除 ${u.nickname}？将保留其历史记录，用户名不能复用。`)
                                )
                                  run(() => api('/admin/users/' + u.id, 'DELETE'));
                              }}
                            >
                              删除
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <button disabled={page === 1} onClick={() => setPage(page - 1)}>
                上一页
              </button>
              <span>第 {page} 页</span>
              <button disabled={users.length < 50} onClick={() => setPage(page + 1)}>
                下一页
              </button>
            </div>
          </section>
        )}
        {(tab === 'ledger' || tab === 'audit') && (
          <section className="admin-card">
            <h2>{tab === 'ledger' ? '筹码变动流水' : '管理操作审计'}</h2>
            {tab === 'ledger' && (
              <div className="list-toolbar">
                <input
                  placeholder="用户 ID（可选）"
                  value={userFilter}
                  onChange={(e) => setUserFilter(e.target.value)}
                />
                <input
                  placeholder="手牌 ID（可选）"
                  value={handFilter}
                  onChange={(e) => setHandFilter(e.target.value)}
                />
                <button
                  onClick={() =>
                    run(async () => {
                      setPage(1);
                      setRows(
                        await api(
                          '/admin/ledger?userId=' +
                            encodeURIComponent(userFilter) +
                            '&handId=' +
                            encodeURIComponent(handFilter),
                        ),
                      );
                    })
                  }
                >
                  筛选
                </button>
              </div>
            )}
            <div className="table-overflow">
              <table>
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>类型 / 操作</th>
                    <th>目标用户</th>
                    <th>变动 / 详情</th>
                    <th>原因</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((x) => (
                    <tr key={x.id}>
                      <td>{new Date(x.createdAt).toLocaleString()}</td>
                      <td>{tab === 'ledger' ? ledgerLabel(x.type) : x.operation}</td>
                      <td>{x.userId ?? x.targetId}</td>
                      <td>
                        {tab === 'ledger'
                          ? `${fmt(x.delta)}（${fmt(x.before)} → ${fmt(x.after)}）`
                          : JSON.stringify(x.data)}
                      </td>
                      <td>{tab === 'ledger' ? ledgerReason(x) : x.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <button
                disabled={page === 1 || busy}
                onClick={() =>
                  run(async () => {
                    const n = page - 1;
                    setRows(
                      await api(
                        '/admin/' +
                          tab +
                          '?page=' +
                          n +
                          '&userId=' +
                          encodeURIComponent(userFilter) +
                          '&handId=' +
                          encodeURIComponent(handFilter),
                      ),
                    );
                    setPage(n);
                  })
                }
              >
                上一页
              </button>
              <span>第 {page} 页</span>
              <button
                disabled={rows.length < 50 || busy}
                onClick={() =>
                  run(async () => {
                    const n = page + 1;
                    setRows(
                      await api(
                        '/admin/' +
                          tab +
                          '?page=' +
                          n +
                          '&userId=' +
                          encodeURIComponent(userFilter) +
                          '&handId=' +
                          encodeURIComponent(handFilter),
                      ),
                    );
                    setPage(n);
                  })
                }
              >
                下一页
              </button>
            </div>
          </section>
        )}
        {tab === 'config' && room && config && (
          <section className="admin-card">
            <div className="list-toolbar">
              <div>
                <h2>房间参数</h2>
                <p className="muted">等待状态可修改，保存会取消倒计时并清除所有准备。</p>
              </div>
              <button
                disabled={busy}
                onClick={() =>
                  run(() => api('/admin/room/' + (room.paused ? 'resume' : 'pause'), 'POST', {}))
                }
              >
                {room.paused ? '恢复开局' : '暂停下一手'}
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                run(() => api('/admin/room/config', 'PATCH', { config, expectedVersion: room.version }));
              }}
            >
              <div className="config-grid">
                {Object.entries(configLabels).map(([k, label]) => (
                  <label key={k}>
                    {label}
                    <input
                      type="number"
                      required
                      value={config[k]}
                      onChange={(e) =>
                        setConfig({
                          ...config,
                          [k]: ['smallBlind', 'bigBlind', 'minBuyIn'].includes(k)
                            ? e.target.value
                            : Number(e.target.value),
                        })
                      }
                    />
                  </label>
                ))}
              </div>
              <button
                className="primary"
                disabled={busy || !['WAITING', 'STARTING'].includes(room.phase)}
              >
                保存配置
              </button>
            </form>
            <div className="table-reset">
              <div>
                <h3>重置牌桌</h3>
                <p>
                  清空历史牌局与座位，下一手从第 1 手开始。
                  {room.phase === 'PLAYING' ? '请等待本手结算。' : ''}
                </p>
              </div>
              <button
                className="danger"
                disabled={
                  busy ||
                  room.phase === 'PLAYING' ||
                  !!room.maintenance ||
                  room.recoveryUntil > Date.now() / 1000
                }
                onClick={() => {
                  setError('');
                  setConfirmation('');
                  setReset({
                    expectedVersion: room.version,
                    requestId: cryptoId(),
                    sequence: room.sequence,
                  });
                }}
              >
                重置牌桌
              </button>
            </div>
          </section>
        )}
      </main>
      {reset && (
        <Modal
          title="确认重置牌桌"
          onClose={() => {
            if (!busy) setReset(null);
          }}
        >
          <p>
            当前记录至第 {reset.sequence}{' '}
            手。将永久删除所有手牌和行动记录，清空牌桌动态及座位。所有玩家需要重新入座。
          </p>
          <p>保留账号、头像、余额、累计盈亏、筹码流水、管理日志及房间配置。旧流水不再显示底牌和手数。</p>
          <label>
            输入“重置牌桌”确认
            <input
              value={confirmation}
              disabled={busy}
              onChange={(event) => setConfirmation(event.target.value)}
              autoComplete="off"
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button
            className="danger wide"
            disabled={busy || confirmation !== '重置牌桌'}
            onClick={async () => {
              const { requestId, expectedVersion } = reset;
              if (
                await run(
                  () => api('/admin/room/reset', 'POST', { requestId, expectedVersion, confirmation }),
                  '牌桌已重置，下一手为第 1 手',
                )
              )
                setReset(null);
            }}
          >
            永久清空牌局并重置
          </button>
          <button className="text-button wide" disabled={busy} onClick={() => setReset(null)}>
            取消
          </button>
        </Modal>
      )}
      {resetProfit && (
        <Modal title="清零所有人盈亏" onClose={() => setResetProfit(false)}>
          <p>
            将所有账号的累计水上、水下记录清零，从此重新累计。现有筹码和历史牌局保持不变，进行中的本手在结算后计入新盈亏。
          </p>
          {error && <p className="error">{error}</p>}
          <button
            className="primary wide"
            disabled={busy}
            onClick={async () => {
              resetRequest.current ??= cryptoId();
              if (
                await run(
                  () => api('/admin/profits/reset', 'POST', { requestId: resetRequest.current }),
                  '已清零所有玩家的累计盈亏',
                )
              )
                setResetProfit(false);
            }}
          >
            确认清零所有人盈亏
          </button>
        </Modal>
      )}
      {bulk && (
        <Modal title="统一设置所有人筹码" onClose={() => setBulk(null)}>
          <form onSubmit={submitBulk}>
            <p>
              将全部 <b>{bulk.users.length}</b>{' '}
              个未删除账号（含管理员、离线和禁用账号）的余额统一设置为指定值。
            </p>
            <label>
              统一余额
              <input
                inputMode="numeric"
                maxLength={10}
                required
                value={bulkAmount}
                onChange={(e) => {
                  setBulkAmount(e.target.value);
                  bulkRequest.current = null;
                }}
                aria-label="统一余额"
                placeholder="例如 1000"
              />
            </label>
            <p className="fine">
              这是设置最终余额，会增加或扣减筹码。当前手牌结束后才能执行，每个账号均有流水记录。
            </p>
            <div className="bulk-preview">
              {bulk.users.map((u: any) => (
                <div key={u.id}>
                  <span>
                    {u.nickname} · {u.username}
                  </span>
                  <span>
                    {fmt(u.balance)} → <b>{integer(bulkAmount) ? fmt(bulkAmount) : '—'}</b>
                  </span>
                </div>
              ))}
            </div>
            {bulk.handInProgress && <p className="error">当前有进行中的手牌，请结束后刷新预览。</p>}
            {error && <p className="error">{error}</p>}
            <button type="button" className="text-button" disabled={busy} onClick={refreshBulk}>
              刷新全部账号预览
            </button>
            <button
              className="primary wide"
              disabled={
                busy || bulk.handInProgress || !integer(bulkAmount) || BigInt(bulkAmount) > 1000000000n
              }
            >
              确认统一设置 {bulk.users.length} 人余额
            </button>
          </form>
        </Modal>
      )}
      {create && (
        <Modal title="创建玩家账号" onClose={() => setCreate(false)}>
          <form onSubmit={submitCreate}>
            <label>
              用户名
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                pattern="[A-Za-z0-9_]{1,32}"
                required
                maxLength={32}
              />
            </label>
            <label>
              昵称
              <input
                value={newNick}
                onChange={(e) => setNewNick(e.target.value)}
                maxLength={20}
                placeholder="不填则使用用户名"
              />
            </label>
            <label>
              初始密码
              <input
                type="password"
                value={newPw}
                onChange={(e) => setNewPw(e.target.value)}
                minLength={8}
                maxLength={128}
                required
                autoComplete="new-password"
              />
            </label>
            <p className="fine">新账号初始筹码为 0，角色固定为普通玩家。</p>
            {error && <p className="error">{error}</p>}
            <button className="primary wide" disabled={busy}>
              创建账号
            </button>
          </form>
        </Modal>
      )}
      {selected && (
        <Modal
          title={operation === 'chips' ? '调整筹码' : operation === 'password' ? '重置密码' : '修改昵称'}
          onClose={() => setSelected(null)}
        >
          <p>
            {selected.nickname} · {selected.username}
          </p>
          <form onSubmit={submitEdit}>
            {operation === 'chips' && (
              <>
                <p className="muted">当前余额：{fmt(selected.balance)}</p>
                {selected.participating && <p className="error">本手参与者在结算前不能改码。</p>}
                <label>
                  操作方式
                  <select
                    value={mode}
                    onChange={(e) => {
                      setMode(e.target.value);
                      chipRequest.current = null;
                    }}
                  >
                    <option value="ADD">增加筹码</option>
                    <option value="SUBTRACT">扣减筹码</option>
                    <option value="SET">设置余额</option>
                  </select>
                </label>
              </>
            )}
            <label>
              {operation === 'password'
                ? '新密码（8～128位）'
                : operation === 'chips'
                  ? '筹码数量'
                  : '新昵称'}
              <input
                type={operation === 'password' ? 'password' : 'text'}
                inputMode={operation === 'chips' ? 'numeric' : undefined}
                value={value}
                onChange={(e) => {
                  setValue(e.target.value);
                  chipRequest.current = null;
                }}
                required
                minLength={operation === 'password' ? 8 : undefined}
                maxLength={operation === 'password' ? 128 : operation === 'nickname' ? 20 : 19}
              />
            </label>
            {operation === 'chips' && (
              <>
                <label>
                  调整原因（选填）
                  <input
                    placeholder="可不填，直接确认即可"
                    aria-required="false"
                    maxLength={500}
                    value={reason}
                    onChange={(e) => {
                      setReason(e.target.value);
                      chipRequest.current = null;
                    }}
                  />
                </label>
                <p>
                  预期余额：<strong>{preview !== null ? fmt(preview) : '—'}</strong>
                </p>
              </>
            )}
            {error && <p className="error">{error}</p>}
            <button
              className="primary wide"
              disabled={
                busy ||
                (operation === 'chips' && (selected.participating || preview === null || preview < 0n))
              }
            >
              确认修改
            </button>
          </form>
        </Modal>
      )}
    </div>
  );
}
