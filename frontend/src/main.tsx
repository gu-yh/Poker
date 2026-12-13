import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { api, setCsrf } from './api';
import type { User } from './model';
import { Card } from './Card';
import { Table } from './Table';
import { Admin } from './Admin';
import './style.css';
function App() {
  const [user, setUser] = useState<User | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState('');
  const [name, setName] = useState(''),
    [password, setPassword] = useState(''),
    [old, setOld] = useState(''),
    [busy, setBusy] = useState(false),
    [change, setChange] = useState(false);
  useEffect(() => {
    api('/auth/me')
      .then((d) => {
        setCsrf(d.csrfToken);
        setUser(d.user);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);
  async function login(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const d = await api('/auth/login', 'POST', { username: name, password });
      setCsrf(d.csrfToken);
      setUser(d.user);
      setPassword('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function changePassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const d = await api('/auth/change-password', 'POST', { oldPassword: old, newPassword: password });
      setCsrf(d.csrfToken);
      setUser(d.user);
      setChange(false);
      setPassword('');
      setOld('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function logout() {
    try {
      await api('/auth/logout', 'POST', {});
    } finally {
      setCsrf('');
      setUser(null);
    }
  }
  if (loading) return <div className="loading">正在连接同桌…</div>;
  if (!user)
    return (
      <main className="login">
        <div className="login-art">
          <div className="eyebrow">FRIENDS · HOLD’EM CLUB</div>
          <h1>
            好牌，
            <br />
            留给同桌的人。
          </h1>
          <p>
            一张牌桌，几个老朋友。
            <br />
            今晚的下一手，等你入座。
          </p>
          <div className="art-cards">
            <Card value="As" />
            <Card value="Ah" />
          </div>
          <span className="art-footer">PRIVATE TABLE / NO LIMIT / 12 SEATS</span>
        </div>
        <div className="login-panel">
          <div className="brand">
            ♠ <span>同桌</span>
            <small>私人德州扑克</small>
          </div>
          <form onSubmit={login}>
            <h2>欢迎回到牌桌</h2>
            <p className="muted">使用房主为你创建的账号登录</p>
            <label>
              用户名
              <input
                autoComplete="username"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                maxLength={32}
              />
            </label>
            <label>
              密码
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                maxLength={128}
              />
            </label>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button className="primary wide" disabled={busy}>
              {busy ? '正在登录…' : '登录并进入牌桌 →'}
            </button>
            <p className="fine">仅供朋友间娱乐 · 使用虚拟筹码 · 无需支付</p>
          </form>
          <p className="privacy-note">观战仅显示已公开的手牌</p>
        </div>
      </main>
    );
  if (user.mustChangePassword || change)
    return (
      <div className="password-page">
        <div className="brand">♠ 同桌</div>
        <form className="modal" onSubmit={changePassword}>
          <h2>{user.mustChangePassword ? '设置你的新密码' : '修改密码'}</h2>
          <p className="muted">
            {user.mustChangePassword
              ? '首次登录需先修改初始密码，之后即可进入牌桌。'
              : '修改后其他登录会话会失效，牌桌将重新连接。'}
          </p>
          <label>
            原密码
            <input
              type="password"
              autoComplete="current-password"
              required
              value={old}
              onChange={(e) => setOld(e.target.value)}
              maxLength={128}
            />
          </label>
          <label>
            新密码（8～128位）
            <input
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && <p className="error">{error}</p>}
          <button className="primary wide" disabled={busy}>
            保存新密码
          </button>
          <button
            type="button"
            className="text-button"
            onClick={() => (user.mustChangePassword ? logout() : setChange(false))}
          >
            {user.mustChangePassword ? '退出登录' : '返回牌桌'}
          </button>
        </form>
      </div>
    );
  if (location.pathname === '/admin')
    return user.role === 'admin' ? (
      <Admin user={user} logout={logout} />
    ) : (
      <div className="password-page">
        <h2>需要管理员权限</h2>
        <a href="/">返回牌桌</a>
      </div>
    );
  return (
    <Table
      user={user}
      logout={logout}
      changePassword={() => {
        setError('');
        setChange(true);
      }}
      expired={() => setUser(null)}
    />
  );
}
createRoot(document.getElementById('root')!).render(<App />);
