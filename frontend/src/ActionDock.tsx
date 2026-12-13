import { useState } from 'react';
import { type State, fmt, integer, shortcut, potShortcut } from './model';
import { Card, symbols } from './Card';
import { TurnClock, netLabel } from './shared';
type DockProps = {
  state: State;
  now: number;
  myTurn: boolean;
  blocked: boolean;
  readyText: string;
  focusId: string | null;
  focusBoard: number;
  names: (uid: string) => string;
  cmd: (command: string, payload?: Record<string, unknown>) => Promise<boolean | undefined>;
};
export function ActionDock({
  state: s,
  now,
  myTurn,
  blocked,
  cmd,
  readyText,
  focusId,
  focusBoard,
  names,
}: DockProps) {
  const user = s.me;
  const [target, setTarget] = useState('');
  const [multiples, setMultiples] = useState(() => sessionStorage.getItem('shortcutMode') === 'multiples');
  const h = s.hand,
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
  const voting = h?.status === 'VOTING',
    running = h?.status === 'RUNOUT';
  const result = s.phase === 'RESULT' && h?.status === 'SETTLED';
  const boards: string[][] = [h?.board ?? []];
  if (h?.secondBoard) boards.push(h.secondBoard);
  const best = focusId ? h.players[focusId].showdown[focusBoard] : null;
  const remaining = (deadline: number | null) => (deadline ? Math.max(0, Math.ceil(deadline - now)) : 0);
  const targetValid =
    integer(target) &&
    BigInt(target) > BigInt(h?.currentBet ?? '0') &&
    BigInt(target) <= BigInt(legal.maxRaiseTo) &&
    (BigInt(target) >= BigInt(legal.minRaiseTo) || target === legal.maxRaiseTo) &&
    legal.raiseAllowed;
  const away = mySeat?.awayUntil;
  return (
    <footer
      className={'action-dock stable-dock ' + (myTurn ? 'your-turn' : '')}
      data-my-turn={myTurn ? 'true' : 'false'}
    >
      <div className="action-area">
        <div className="action-top">
          <span className="turn-label" role="status">
            <span className="turn-dot" />
            {myTurn
              ? '轮到你操作'
              : voting
                ? '选择发牌次数'
                : running
                  ? '全下发牌中'
                  : dealing
                    ? '正在发牌'
                    : s.phase === 'RESULT'
                      ? '本手已结束'
                      : participating
                        ? myPlayer.folded
                          ? '已弃牌 · 等待结算'
                          : '等待其他玩家行动'
                        : away
                          ? '暂离中'
                          : mySeat?.ready
                            ? '已准备'
                            : mySeat
                              ? '等待准备开局'
                              : '观战中 · 点击空座加入'}
          </span>
          <span
            className="action-context"
            title={
              myTurn ? `需跟注 ${fmt(legal.toCall)} · 最小加至 ${fmt(legal.minRaiseTo)}` : readyText
            }
          >
            {myTurn ? `需跟注 ${fmt(legal.toCall)} · 最小加至 ${fmt(legal.minRaiseTo)}` : readyText}
          </span>
          {h?.canShowCards && !dealing && (
            <div className="personal-reveal">
              <span>
                {myPlayer.hole.map((c: string) => c[0].replace('T', '10') + symbols[c[1]]).join(' ')}
              </span>
              <button disabled={blocked} onClick={() => cmd('SHOW_CARDS')}>
                亮出手牌
              </button>
            </div>
          )}
          <div className="phase-control">
            {away ? (
              <button className="primary" disabled={blocked} onClick={() => cmd('RETURN')}>
                返回 · {remaining(away)}s
              </button>
            ) : mySeat && !participating ? (
              <button
                className={mySeat.ready ? '' : 'primary'}
                disabled={blocked || BigInt(s.me.balance) < BigInt(s.config.bigBlind)}
                onClick={() => cmd(mySeat.ready ? 'CANCEL_READY' : 'READY')}
              >
                {mySeat.ready
                  ? '取消准备'
                  : s.phase === 'RESULT' || mySeat.waiting
                    ? '准备下一局'
                    : `准备 ${remaining(mySeat.readyDeadline)}s`}
              </button>
            ) : (
              <button disabled>{participating ? '对局中' : '等待入座'}</button>
            )}
          </div>
        </div>
        <div className={'clock-slot ' + (!myTurn ? 'clock-waiting' : '')}>
          {running ? null : h?.actor && s.phase === 'PLAYING' ? (
            <TurnClock
              deadline={h.actionDeadline}
              duration={h.actionTimeoutSeconds ?? s.config.actionTimeoutSeconds}
              now={now}
            />
          ) : (
            <div className="turn-clock idle-clock">
              <span className="clock-text">
                {s.phase === 'RESULT' ? '结算展示中' : voting ? '等待投票' : '等待牌局开始'}
              </span>
            </div>
          )}
        </div>
        {result ? (
          <section className="result-summary" aria-label="本手结算">
            {best && (
              <div className="result-best">
                <strong>
                  {boards.length > 1 ? '第' + (focusBoard + 1) + '套 · ' : ''}
                  {names(focusId!)} · {best.name}
                </strong>
                <div className="best-five" aria-label="最佳五张">
                  {best.cards.map((c: string) => (
                    <Card value={c} small key={c} />
                  ))}
                </div>
                <b>{netLabel(h.players[focusId!].net)}</b>
              </div>
            )}
            <div className="pot-list" aria-label="各池分配">
              {h.pots.flatMap((pot: any, i: number) =>
                (pot.runs ?? [pot]).map((run: any, bi: number) => (
                  <span key={i + '-' + bi}>
                    {i ? '边池 ' + i : '主池'}
                    {boards.length > 1 ? ' · 第' + (bi + 1) + '套' : ''} ·{' '}
                    {run.winners
                      .map((uid: string) => names(uid) + ' 获 ' + fmt(run.awards[uid]))
                      .join('、')}
                  </span>
                )),
              )}
            </div>
          </section>
        ) : (
          <>
            {voting ? (
              <div className="vote-progress">
                全下投票 · {h.vote.cast}/{h.vote.eligible} 人已投 · 剩余 {remaining(h.vote.deadline)} 秒
              </div>
            ) : (
              <div className="shortcuts">
                <button
                  disabled={
                    blocked ||
                    !myTurn ||
                    !legal.raiseAllowed ||
                    BigInt(legal.minRaiseTo) > BigInt(legal.maxRaiseTo)
                  }
                  onClick={() => setTarget(legal.minRaiseTo)}
                >
                  {myTurn && h?.currentBet === '0' ? '最小下注' : '最小加注'}
                </button>
                <button
                  className="shortcut-mode"
                  onClick={() => {
                    sessionStorage.setItem('shortcutMode', multiples ? 'pot' : 'multiples');
                    setMultiples(!multiples);
                  }}
                  title="切换底池比例与倍数"
                >
                  {multiples ? '切换比例' : '切换倍数'}
                </button>
                {!multiples
                  ? (['1/3池', '半池', '2/3池', '满池'] as const).map((label) => {
                      const value = potShortcut(label, h?.pot ?? '0', h?.currentBet ?? '0', legal);
                      return (
                        <button
                          key={label}
                          title={'本轮至 ' + fmt(value.target)}
                          disabled={blocked || !myTurn || value.disabled}
                          onClick={() => setTarget(value.target)}
                        >
                          {label}
                        </button>
                      );
                    })
                  : [2, 3, 5, 10].map((n) => {
                      const v = shortcut(
                        n,
                        h?.currentBet ?? '0',
                        h?.bb ?? s.config.bigBlind,
                        legal.minRaiseTo,
                        legal.maxRaiseTo,
                        legal.raiseAllowed,
                      );
                      return (
                        <button
                          key={n}
                          title={`填入加注至 ${n}×当前注额，${v.target}`}
                          disabled={blocked || !myTurn || v.disabled}
                          onClick={() => setTarget(v.target)}
                        >
                          {n}×
                        </button>
                      );
                    })}
                <button
                  disabled={blocked || !myTurn || !legal.actions.includes('ALL_IN')}
                  onClick={() => setTarget(legal.maxRaiseTo)}
                >
                  All-in
                </button>
              </div>
            )}
            {voting ? (
              <div className="vote-actions">
                {myPlayer && !myPlayer.folded && !h.vote.mine ? (
                  <>
                    <button disabled={blocked} onClick={() => cmd('VOTE_RUNS', { count: 1 })}>
                      发一次
                    </button>
                    <button
                      className="primary"
                      disabled={blocked}
                      onClick={() => cmd('VOTE_RUNS', { count: 2 })}
                    >
                      同意发两次
                    </button>
                  </>
                ) : (
                  <strong>{h.vote.mine ? '你已投票' : '等待争池玩家投票'}</strong>
                )}
              </div>
            ) : (
              <div className="actions">
                <button
                  className="danger"
                  disabled={blocked || !myTurn}
                  onClick={() => cmd('ACT', { action: 'FOLD' })}
                >
                  弃牌
                </button>
                {!myTurn || legal.actions.includes('CHECK') ? (
                  <button disabled={blocked || !myTurn} onClick={() => cmd('ACT', { action: 'CHECK' })}>
                    过牌
                  </button>
                ) : (
                  <button disabled={blocked || !myTurn} onClick={() => cmd('ACT', { action: 'CALL' })}>
                    跟注 {fmt(BigInt(legal.toCall) < BigInt(s.me.balance) ? legal.toCall : s.me.balance)}
                  </button>
                )}
                <label className="amount-input">
                  <span>本轮下注总额</span>
                  <input
                    inputMode="numeric"
                    maxLength={19}
                    aria-label="本轮下注总额"
                    placeholder={myTurn ? legal.minRaiseTo : '等待轮到你'}
                    value={target}
                    onChange={(e) => setTarget(e.target.value)}
                    disabled={blocked || !myTurn}
                  />
                </label>
                <button
                  className="primary"
                  disabled={
                    blocked ||
                    !myTurn ||
                    (!targetValid && !(target === legal.maxRaiseTo && legal.actions.includes('ALL_IN')))
                  }
                  onClick={() => {
                    cmd('ACT', {
                      action:
                        target === legal.maxRaiseTo
                          ? 'ALL_IN'
                          : h.currentBet === '0'
                            ? 'BET_TO'
                            : 'RAISE_TO',
                      targetTotal: target,
                    });
                    setTarget('');
                  }}
                >
                  {myTurn && target === legal.maxRaiseTo
                    ? '确认全下'
                    : myTurn && h?.currentBet === '0'
                      ? '确认下注'
                      : '确认加注'}
                </button>
              </div>
            )}
            <small className="action-hint muted">
              {voting
                ? '全员同意才发两次；反对或超时均发一次。'
                : myTurn && integer(target) && BigInt(target) > BigInt(myPlayer?.street ?? '0')
                  ? `${target === legal.maxRaiseTo ? '全下确认 · ' : ''}本轮至 ${fmt(target)}，本次再投入 ${fmt(BigInt(target) - BigInt(myPlayer?.street ?? '0'))}`
                  : !participating && mySeat && BigInt(s.me.balance) < BigInt(s.config.bigBlind)
                    ? '筹码不足，请补码或观战'
                    : myTurn
                      ? '选择操作后确认下注金额'
                      : '轮到你时即可操作，当前下注按钮暂不可用'}
            </small>
          </>
        )}
      </div>
      <div className="room-actions">
        {mySeat && !away && (
          <button disabled={blocked} onClick={() => cmd(mySeat.awayAfterHand ? 'RETURN' : 'AWAY')}>
            {mySeat.awayAfterHand ? '取消暂离' : participating ? '本手后暂离' : '暂离 5 分钟'}
          </button>
        )}
        <button disabled={blocked} onClick={() => cmd('SPECTATE')}>
          {mySeat?.sitOut ? '本局结束后观战' : '观战'}
        </button>
        <button
          disabled={blocked}
          onClick={() => {
            if (!participating || window.confirm('退出将立即弃牌；全下者保留底池资格。确定退出房间？'))
              cmd('LEAVE_ROOM');
          }}
        >
          退出房间 ↗
        </button>
      </div>
    </footer>
  );
}
