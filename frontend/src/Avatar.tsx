import { useState } from 'react';
import { Modal } from './shared';
import { api } from './api';

type Player = { nickname: string; avatar?: string | null } & ({ id: string } | { userId: string });
const presets = ['🐼', '🦊', '🐯', '🦁', '🐱', '🐶', '🐸', '🐧', '🐳', '🦉', '🐨', '🐰'];

export function Avatar({ player, className = 'avatar' }: { player?: Player; className?: string }) {
  const value = player?.avatar;
  return (
    <span className={'profile-avatar ' + className} aria-hidden="true">
      {player && value?.length === 64 ? (
        <img alt="" src={'/api/v1/avatars/' + ('id' in player ? player.id : player.userId) + '/' + value} />
      ) : (
        value || Array.from(player?.nickname || '玩')[0]
      )}
    </span>
  );
}

async function crop(file: File) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 8 * 1024 * 1024)
    throw Error('请选择不超过 8 MB 的 JPG、PNG 或 WebP 图片。');
  const bitmap = await createImageBitmap(file);
  try {
    const size = 96,
      side = Math.min(bitmap.width, bitmap.height);
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d')!;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(
      bitmap,
      (bitmap.width - side) / 2,
      (bitmap.height - side) / 2,
      side,
      side,
      0,
      0,
      size,
      size,
    );
    const pixels = ctx.getImageData(0, 0, size, size).data;
    return { data: btoa(String.fromCharCode(...pixels)), preview: canvas.toDataURL() };
  } finally {
    bitmap.close();
  }
}

export function AvatarPicker({ player, onClose }: { player: Player; onClose: () => void }) {
  const [choice, setChoice] = useState<string | null | undefined>();
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  function choose(value: string | null) {
    setChoice(value);
    setPreview('');
    setError('');
  }
  async function upload(file: File) {
    setBusy(true);
    setError('');
    try {
      const image = await crop(file);
      setChoice(image.data);
      setPreview(image.preview);
    } catch (e) {
      setError(e instanceof DOMException ? '无法读取这张图片，请重新选择。' : (e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    try {
      await api('/me/avatar', 'PUT', { avatar: choice });
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="个性化头像"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      {preview ? (
        <img className="large-avatar" alt="预览头像" src={preview} />
      ) : (
        <Avatar
          className="large-avatar"
          player={choice === undefined ? player : { ...player, avatar: choice }}
        />
      )}
      <div className="avatar-presets">
        {presets.map((item) => (
          <button
            key={item}
            disabled={busy}
            aria-pressed={item === (choice === undefined ? player.avatar : choice)}
            onClick={() => choose(item)}
          >
            {item}
          </button>
        ))}
      </div>
      <label>
        使用本地图片
        <input
          disabled={busy}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) upload(file);
            event.target.value = '';
          }}
        />
      </label>
      <p className="fine">图片会居中裁剪，仅上传 96 × 96 像素的头像。支持 JPG、PNG、WebP，最大 8 MB。</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary wide" disabled={busy || choice === undefined} onClick={save}>
        保存头像
      </button>
      <button className="text-button wide" disabled={busy} onClick={() => choose(null)}>
        恢复昵称首字
      </button>
    </Modal>
  );
}
