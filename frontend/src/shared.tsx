import { fmt } from './model';
export function Profit({ value = '0' }: { value?: string }) {
  const n = BigInt(value);
  return (
    <span
      className={'player-profit ' + (n > 0n ? 'above' : n < 0n ? 'below' : 'even')}
      title="累计牌局盈亏，补码减码不计入"
    >
      {n > 0n ? '水上 +' : n < 0n ? '水下 −' : '平水 '}
      {fmt(n < 0n ? -n : n)}
    </span>
  );
}
export function TurnClock({
  deadline,
  duration,
  now,
  compact = false,
}: {
  deadline: number;
  duration: number;
  now: number;
  compact?: boolean;
}) {
  const seconds = Math.max(0, Math.ceil(deadline - now));
  const percent = Math.max(0, Math.min(100, ((deadline - now) / duration) * 100));
  return (
    <div
      className={'turn-clock ' + (seconds <= 5 ? 'urgent ' : '') + (compact ? 'compact' : '')}
      role="progressbar"
      aria-label="行动倒计时"
      aria-valuemin={0}
      aria-valuemax={duration}
      aria-valuenow={Math.min(duration, seconds)}
    >
      <div className="clock-track">
        <div className="clock-fill" style={{ width: percent + '%' }} />
      </div>
      <span className="clock-text">
        {compact ? '剩余' : '行动倒计时'} <b>{seconds}</b> 秒
      </span>
    </div>
  );
}
export function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: React.ReactNode;
  onClose: () => void;
}) {
  return (
    <div className="overlay" onClick={onClose}>
      <section
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
      >
        <button className="x" onClick={onClose} aria-label="关闭">
          ×
        </button>
        <h2>{title}</h2>
        {children}
      </section>
    </div>
  );
}
export const netLabel = (n: string) =>
  BigInt(n) > 0n ? '净赢 +' + fmt(n) : BigInt(n) < 0n ? '净输 −' + fmt(-BigInt(n)) : '持平 0';
