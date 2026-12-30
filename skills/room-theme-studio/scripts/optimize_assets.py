"""按场景显示尺寸生成手机用 WebP，保持逻辑坐标及图片长宽比。"""
import argparse
import json
import math
import hashlib
from pathlib import Path
from PIL import Image


def optimize(source, destination, quality=84, density=1.0):
    """输出新工程，保留源图目录，并记录每张图片的压缩量和解码内存。"""
    project = json.loads(source.read_text())
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'assets').mkdir(exist_ok=True)
    used_names = set()
    statistics = []
    used_paths = set()
    for asset in project['assets']:
        original = source.parent / asset['path']
        with Image.open(original) as image:
            image = image.convert('RGBA')
            instances = [o for o in project['objects'] if o['assetId'] == asset['id']]
            edge = max((max(o['width'], o['height']) for o in instances), default=640)
            maximum = 1875 if any(o['kind'] in ('wall', 'floor') for o in instances) else 960
            target = min(maximum, max(96, math.ceil(edge * density)))
            image.thumbnail((target, target), Image.Resampling.LANCZOS)
            filename = Path(asset['path']).stem + '.webp'
            if filename in used_paths:
                suffix = hashlib.sha256(asset['path'].encode()).hexdigest()[:10]
                filename = Path(asset['path']).stem + '-' + suffix + '.webp'
            used_paths.add(filename)
            relative = 'assets/' + filename
            path = destination / relative
            image.save(path, 'WEBP', quality=quality, method=6, exact=True)
            # WebP 的 alpha 按无损通道保存，防止透明边缘变成实底。
            with Image.open(path) as decoded:
                assert decoded.convert('RGBA').getchannel('A').tobytes() == image.getchannel('A').tobytes()
            name = asset['name'].strip() or Path(asset['path']).stem
            unique = name
            index = 2
            while unique in used_names:
                unique = f'{name}-{index}'
                index += 1
            used_names.add(unique)
            asset.update(path=relative, mimeType='image/webp', pixelWidth=image.width,
                         pixelHeight=image.height, materialId=unique, idMode='name')
            statistics.append(dict(name=unique, sourceBytes=original.stat().st_size,
                                   bytes=path.stat().st_size, width=image.width, height=image.height,
                                   decodedRGBABytes=image.width*image.height*4))
    project['schemaVersion'] = '1.2'
    project['backgroundMaterialId'] = project['theme']['name'] + '-背景'
    project['backgroundIdMode'] = 'name'
    project['mobileProfile'] = {'format':'webp','quality':quality,'density':density,
                                'backgroundMaxEdge':1875,'spriteMaxEdge':960,'targetZipBytes':5*1024*1024}
    (destination/'scene.json').write_text(json.dumps(project, ensure_ascii=False, indent=2))
    (destination/'compression-report.json').write_text(json.dumps({'assets':statistics,
        'sourceBytes':sum(a['sourceBytes'] for a in statistics),
        'optimizedBytes':sum(a['bytes'] for a in statistics),
        'decodedRGBABytes':sum(a['decodedRGBABytes'] for a in statistics)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--quality', type=int, default=84)
    parser.add_argument('--density', type=float, default=1.0)
    args = parser.parse_args()
    if args.scene.parent.resolve() == args.destination.resolve():
        parser.error('输出目录必须与原始工程目录不同')
    optimize(args.scene, args.destination, args.quality, args.density)
