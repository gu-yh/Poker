import base64
import binascii
import hashlib
import struct
import zlib

from .game import RuleError, require

SIZE = 96
PRESETS = ('🐼','🦊','🐯','🦁','🐱','🐶','🐸','🐧','🐳','🦉','🐨','🐰')

def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

def parse_avatar(value):
    if value is None or value in PRESETS:
        return value, None
    require(isinstance(value, str), 'INVALID_AVATAR', '头像格式错误', 422)
    try:
        pixels = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise RuleError('INVALID_AVATAR', '头像数据无效', 422)
    stride = SIZE * 4
    require(len(pixels) == SIZE * stride, 'INVALID_AVATAR', '头像尺寸错误', 422)
    rows = b''.join(b'\0' + pixels[start:start+stride] for start in range(0, len(pixels), stride))
    header = struct.pack('>IIBBBBB', SIZE, SIZE, 8, 6, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
           + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    return hashlib.sha256(png).hexdigest(), png
