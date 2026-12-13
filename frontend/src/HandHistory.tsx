import { useEffect, useState } from 'react';
import { api } from './api';
import { fmt, stages } from './model';
import { Modal, netLabel } from './shared';
import { Card } from './Card';
import { Avatar } from './Avatar';

type HandRow = { id: string; sequence: number; status: string; createdAt: string };
type Detail = {
  board: string[];
  secondBoard?: string[];
  players: Record<
    string,
    {
      id: string;
      seat: number;
      hole: (string | null)[];
      net: string;
      refund: string;
      rankName: string;
      showdown?: { name: string }[];
    }
  >;
};
type Ranking = {
  id: string;
  nickname: string;
  avatar: string | null;
  profit: string;
  best: string;
  wins: number;
  hands: number;
};
type Panel = { onClose: () => void };

function Records<T>({ path, children }: { path: string; children: (rows: T) => React.ReactNode }) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setError('');
    api(path)
      .then((result) => {
        if (current) setData(result);
      })
      .catch((err) => {
        if (current) setError(err.message);
      });
    return () => {
      current = false;
    };
  }, [path, attempt]);
  if (error)
    return (
      <p className="error" role="alert">
        {error} <button onClick={() => setAttempt(attempt + 1)}>重试</button>
      </p>
    );
  return data ? children(data) : <p role="status">正在加载…</p>;
}

function HandDetail({ id }: { id: string }) {
  return (
    <Records<Detail> path={'/room/hands/' + id}>
      {(detail) => (
        <div className="history-detail">
          {[detail.board, ...(detail.secondBoard ? [detail.secondBoard] : [])].map((board, index) => (
            <div className="cards" key={index}>
              {detail.secondBoard && '第' + (index + 1) + '套'}
              {board.map((card) => (
                <Card value={card} small key={card} />
              ))}
            </div>
          ))}
          {Object.values(detail.players).map((player) => (
            <div key={player.id}>
              {player.seat}号位{' '}
              <div className="cards">
                {player.hole.map((card, index) => (
                  <Card key={index} value={card} small />
                ))}
              </div>
              <span>
                {player.showdown?.map((row) => row.name).join(' / ') ?? player.rankName} ·{' '}
                {netLabel(player.net)} · 退回 {fmt(player.refund)}
              </span>
            </div>
          ))}
        </div>
      )}
    </Records>
  );
}

export function HandHistory({ onClose }: Panel) {
  const [mine, setMine] = useState(false);
  const [sequence, setSequence] = useState('');
  const [filter, setFilter] = useState('');
  const [cursors, setCursors] = useState<number[]>([]);
  const [selected, setSelected] = useState('');
  const before = cursors.at(-1);
  const path =
    '/room/hands?mine=' +
    mine +
    (filter ? '&sequence=' + filter : '') +
    (before ? '&before=' + before : '');
  function changePage(next: number[]) {
    setCursors(next);
    setSelected('');
  }
  return (
    <Modal title="手牌记录" onClose={onClose}>
      <form
        className="history-search"
        onSubmit={(event) => {
          event.preventDefault();
          setFilter(sequence);
          changePage([]);
        }}
      >
        <input
          type="text"
          inputMode="numeric"
          aria-label="手牌编号"
          placeholder="输入手数"
          pattern="[1-9][0-9]{0,8}"
          value={sequence}
          onChange={(event) => setSequence(event.target.value)}
        />
        <button>查询</button>
        <button
          type="button"
          aria-pressed={mine}
          onClick={() => {
            setMine(!mine);
            changePage([]);
          }}
        >
          只看我参与的
        </button>
      </form>
      <Records<HandRow[]> key={path} path={path}>
        {(hands) => (
          <>
            <div className="scroll-list">
              {hands.length ? (
                hands.map((hand) => (
                  <div key={hand.id}>
                    <button
                      className="history-item"
                      aria-expanded={selected === hand.id}
                      onClick={() => setSelected(selected === hand.id ? '' : hand.id)}
                    >
                      第 {hand.sequence} 手 · {stages[hand.status] ?? hand.status}
                      <small>{new Date(hand.createdAt).toLocaleString()}</small>
                    </button>
                    {selected === hand.id && <HandDetail id={hand.id} />}
                  </div>
                ))
              ) : (
                <p>没有符合条件的手牌记录</p>
              )}
            </div>
            <div className="pagination">
              <button disabled={!before} onClick={() => changePage(cursors.slice(0, -1))}>
                上一页
              </button>
              第 {cursors.length + 1} 页
              <button
                disabled={hands.length < 20}
                onClick={() => changePage([...cursors, hands.at(-1)!.sequence])}
              >
                下一页
              </button>
            </div>
          </>
        )}
      </Records>
    </Modal>
  );
}

export function Standings({ onClose }: Panel) {
  const [days, setDays] = useState('0');
  const path = '/room/standings?days=' + days;
  return (
    <Modal title="好友战绩" onClose={onClose}>
      <select aria-label="战绩时间范围" value={days} onChange={(event) => setDays(event.target.value)}>
        <option value="0">全部牌局</option>
        <option value="1">最近 24 小时</option>
        <option value="7">最近 7 天</option>
        <option value="30">最近 30 天</option>
      </select>
      <p className="fine">按已结算牌局的净盈亏排名，胜率为净赢手数占比。重置牌桌后重新统计。</p>
      <Records<Ranking[]> path={path} key={days}>
        {(rows) => (
          <div className="scroll-list standings">
            {rows.length ? (
              rows.map((row, index) => (
                <div key={row.id}>
                  <span>{index + 1}</span>
                  <Avatar player={row} />
                  <div>
                    <b>{row.nickname}</b>
                    <small>
                      {row.hands} 手 · 胜率 {((100 * row.wins) / row.hands).toFixed(1)}%
                    </small>
                  </div>
                  <div>
                    <strong className={BigInt(row.profit) < 0n ? 'negative' : 'positive'}>
                      {netLabel(row.profit)}
                    </strong>
                    <small>单手最高 +{fmt(row.best)}</small>
                  </div>
                </div>
              ))
            ) : (
              <p>暂无已结算牌局</p>
            )}
          </div>
        )}
      </Records>
    </Modal>
  );
}
