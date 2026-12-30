"""验证手机 ZIP 的引用闭包、名称 ID、哈希和解码内存估算。"""
import argparse
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path, PurePosixPath
from PIL import Image


def validate(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        assert len(names)==len(set(names)), 'ZIP 内存在重复路径'
        assert not any(PurePosixPath(n).is_absolute() or '..' in PurePosixPath(n).parts for n in names), '路径越界'
        assert 'scene.json' not in names and not any(n.endswith('.html') for n in names), '手机包混入编辑器'
        assert archive.testzip() is None, 'ZIP 校验失败'
        room=json.loads(archive.read('room.json'))
        assert set(room)=={'suitId','data'}, '布局根字段错误'
        references=set()
        mappings={}
        for obj in room['data']:
            for key in ['centerX','centerY','width','height','boundsLeft','boundsTop','boundsRight','boundsBottom','moveLeft','moveTop','moveRight','moveBottom']:
                assert isinstance(obj[key],(int,float)) and math.isfinite(obj[key]), f'无效坐标 {key}'
            assert obj['width']>0 and obj['height']>0, '图片尺寸必须为正'
            for layer in obj['tiers']:
                assert isinstance(layer['id'],str) and layer['id'].strip(), '当前交付要求名称字符串 ID'
                assert layer['content'] in names, '缺少素材 '+layer['content']
                previous=mappings.setdefault(layer['id'],layer['content'])
                assert previous==layer['content'], '名称 ID 对应多个图片'
                references.add(layer['content'])
        assert {n for n in names if n.startswith('assets/') and not n.endswith('/')}==references, '存在未引用图片'
        manifest=json.loads(archive.read('manifest.json'))
        for item in manifest['files']:
            data=archive.read(item['path'])
            assert len(data)==item['bytes'] and hashlib.sha256(data).hexdigest()==item['sha256'], '清单不匹配'
        pixels=0
        for name in references:
            with Image.open(io.BytesIO(archive.read(name))) as im:
                im.load();pixels+=im.width*im.height
        return {'zipBytes':path.stat().st_size,'uniqueImages':len(references),'estimatedRGBABytes':pixels*4}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    print(json.dumps(validate(parser.parse_args().archive),ensure_ascii=False))
