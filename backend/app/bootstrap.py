"""Create the first administrator from private configuration on an empty database."""
import os
import re
from sqlalchemy import select
from .db import User
from .game import require


def ensure_admin(db, password_hasher):
    if db.scalar(select(User.id).where(User.role == 'admin').limit(1)):
        return
    require(not db.scalar(select(User.id).limit(1)), 'CONFIG_ERROR',
            '数据库已有账号但缺少管理员，请检查数据后再启动', 503)
    username = os.environ.get('BOOTSTRAP_ADMIN_USERNAME', '')
    password = os.environ.get('BOOTSTRAP_ADMIN_PASSWORD', '')
    require(bool(re.fullmatch(r'[A-Za-z0-9_]{1,32}', username)), 'CONFIG_ERROR',
            '首次启动需配置 BOOTSTRAP_ADMIN_USERNAME（1～32位字母、数字或下划线）', 503)
    require(8 <= len(password) <= 128, 'CONFIG_ERROR',
            '首次启动需配置 BOOTSTRAP_ADMIN_PASSWORD（8～128个字符）', 503)
    db.add(User(username=username, normalized_username=username.lower(), nickname='房主',
                password_hash=password_hasher.hash(password), role='admin', must_change_password=True))
