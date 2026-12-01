"""从已经下载的连续 ZIP 前缀提取完整图片，仅用于短片运行验证。"""
import argparse
import json
import struct
import zlib
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--frames', type=int, default=120)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    names = []
    with args.archive.open('rb') as stream:
        while len(names) < args.frames:
            header = stream.read(30)
            if len(header) != 30 or header[:4] != b'PK\x03\x04':
                break
            _, _, flags, method, _, _, crc, size, raw_size, n, extra_n = struct.unpack('<4s5H3I2H', header)
            name = stream.read(n).decode('utf8')
            extra = stream.read(extra_n)
            while extra:
                kind, length = struct.unpack('<HH', extra[:4])
                payload, extra = extra[4:4+length], extra[4+length:]
                if kind == 1:
                    if raw_size == 0xffffffff:
                        raw_size, = struct.unpack('<Q', payload[:8]); payload = payload[8:]
                    if size == 0xffffffff:
                        size, = struct.unpack('<Q', payload[:8])
            if flags & 8:
                raise ValueError('不支持没有前置大小的 ZIP 条目')
            data = stream.read(size)
            if len(data) != size:
                break
            if name.startswith('volliq/M1/AN01/frames/') and name.endswith('.jpg'):
                image = zlib.decompress(data, -15) if method == 8 else data
                if method not in (0, 8) or len(image) != raw_size or zlib.crc32(image) != crc:
                    raise ValueError('图片条目大小/CRC 检查未通过')
                target = args.output / Path(name).name
                target.write_bytes(image)
                names.append(name)
    if len(names) != args.frames:
        raise RuntimeError(f'完整图片不足：{len(names)}/{args.frames}')
    (args.output / 'source.json').write_text(json.dumps({
        'source': 'https://www.kaggle.com/datasets/nhwanigasingha/volliq-multiangle-volleyball-dataset',
        'archive': str(args.archive.resolve()), 'files': names,
        'verification': '提取的各个条目通过原 ZIP CRC；不表示全数据包完整',
        'native_fps_verified': False, 'purpose': '短片推理运行检查，不是准确率评测集'
    }, ensure_ascii=False, indent=2))
    print('已提取完整图片：', len(names))


if __name__ == '__main__':
    main()
