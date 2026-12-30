"""从压缩工程构建独立手机包、编辑包及可双击的编辑器。"""
import argparse
import base64
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
from PIL import Image, ImageOps

SOURCE = Path(__file__).resolve().parent


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def paint(project, directory, background_only=False):
    """统一从工程实例渲染，保持缩放、透明度与层序一致。"""
    surface = Image.new('RGBA', (project['canvas']['width'], project['canvas']['height']), project['canvas']['backgroundColor'])
    for obj in project['objects']:
        if not obj['visible'] or background_only and obj['kind'] not in ('wall', 'floor'):
            continue
        asset = next(a for a in project['assets'] if a['id'] == obj['assetId'])
        image = Image.open(directory / asset['path']).convert('RGBA')
        image = image.resize((max(1, round(obj['width'])), max(1, round(obj['height']))), Image.Resampling.LANCZOS)
        if obj['flipX']:
            image = ImageOps.mirror(image)
        if obj['flipY']:
            image = ImageOps.flip(image)
        if obj['opacity'] != 1:
            image.putalpha(image.getchannel('A').point(lambda n: round(n * obj['opacity'])))
        if obj['rotation']:
            image = image.rotate(-obj['rotation'], expand=True, resample=Image.Resampling.BICUBIC)
        x = round(obj['x'] + obj['width']/2 - image.width/2)
        y = round(obj['y'] + obj['height']/2 - image.height/2)
        surface.alpha_composite(image, (x, y))
    return surface


def bundle(directory, paths, target):
    """包内文件按路径去重，并逐项生成校验清单。"""
    manifest = []
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in sorted(set(paths)):
            data = (directory/name).read_bytes()
            archive.writestr(name, data)
            manifest.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
        archive.writestr('manifest.json', json.dumps({'files':manifest}, ensure_ascii=False))
    return target.stat().st_size


def build(directory):
    scene = directory/'scene.json'
    contract = (SOURCE/'contract.js').read_text()
    script = contract + '\nconst fs=require("fs");const p=migrateContract(JSON.parse(fs.readFileSync(process.argv[1],"utf8")));p.backgroundPath="assets/room-background.webp";process.stdout.write(JSON.stringify({scene:p,...runtimeContract(p),categories}));'
    result = json.loads(subprocess.check_output(['node','-e',script,str(scene)]))
    project = result['scene']
    for name, value in [('scene',project),('room',result['room']),('product',result['product']),('categories',result['categories']),('export-report',result['report'])]:
        write_json(directory/(name+'.json'), value)
    background = paint(project, directory, True)
    background.thumbnail((1875,1875), Image.Resampling.LANCZOS)
    background.convert('RGB').save(directory/'assets/room-background.webp', 'WEBP', quality=84, method=6)
    preview = paint(project, directory)
    preview.thumbnail((1440,1000), Image.Resampling.LANCZOS)
    (directory/'previews').mkdir(exist_ok=True)
    preview.convert('RGB').save(directory/'previews/panorama.webp', 'WEBP', quality=87, method=6)
    files = {a['path']:'data:'+a['mimeType']+';base64,'+base64.b64encode((directory/a['path']).read_bytes()).decode() for a in project['assets']}
    html = (SOURCE/'page.html').read_text().replace('木间 · 复式小窝编辑器', project['theme']['name']+'编辑器').replace('木间 · 复式小窝',project['theme']['name'])
    html = html.replace('/*ZIP_LIB*/',(SOURCE/'jszip.min.js').read_text()).replace('/*APP_JS*/',contract+'\n'+(SOURCE/'app.js').read_text())
    html = html.replace('__PAYLOAD__',json.dumps({'scene':project,'files':files},ensure_ascii=False).replace('<','\\u003c'))
    (directory/'editor').mkdir(exist_ok=True)
    (directory/'editor/index.html').write_text(html)
    (directory/'使用说明.md').write_text('''# 小屋轻量资源\n\n双击「打开编辑器.html」。左右拖动浏览，家具仍能上下摆放。右上「导出手机资源包」只打包当前布局引用的素材与 JSON。「保存编辑工程」携带全部素材库与离线编辑器，可再次打开。导入图片自动等比缩小，支持 WebP 的浏览器转换为 WebP，否则保留 PNG 透明背景。\n\nscene.json 是编辑工程，room.json 是布局，product.json 是商品配置。素材 tiers.id 暂为名称字符串，例如「星猫床」；相同素材的多个实例共用名称 ID。参考客户端的整数模型需要后续映射。主题 SKU、售价和发布 URL 仍待配置。当前包仅包含装修，角色基模与宠物落位在接入时配置。\n\n压缩报告中的 RGBA 内存为唯一运行时图片宽×高×4 的估算，未包含临时缓冲、GPU 和框架开销。真机加载速度及 WebP 解码仍需宿主验收。\n''')
    # 顶层入口不复制内嵌图片，避免交付目录多存一份完整编辑器。
    (directory/'打开编辑器.html').write_text('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=editor/index.html"><title>打开小屋编辑器</title><a href="editor/index.html">打开小屋编辑器</a>')
    references = {tier['content'] for obj in result['room']['data'] for tier in obj['tiers']}
    for path in references:
        if not path.startswith('assets/') or not (directory/path).is_file():
            raise ValueError('运行时图片引用不完整 '+path)
    decoded = 0
    for path in references:
        with Image.open(directory/path) as image:
            decoded += image.width * image.height * 4
    mobile_paths = ['room.json','product.json','categories.json','export-report.json'] + list(references)
    project_paths = mobile_paths + [a['path'] for a in project['assets']] + ['scene.json','editor/index.html','打开编辑器.html','使用说明.md','previews/panorama.webp']
    mobile_size = bundle(directory, mobile_paths, directory/'手机资源包.zip')
    editor_size = bundle(directory, project_paths, directory/'编辑工程.zip')
    report = {'mobileZipBytes':mobile_size,'editorZipBytes':editor_size,'runtimeUniqueImages':len(references),
              'estimatedRuntimeRGBABytes':decoded,'targetZipBytes':5*1024*1024,'withinBudget':mobile_size<=5*1024*1024,
              'note':'RGBA 估算不包含 GPU、临时缓冲和框架开销；真机性能待验证'}
    if (directory/'compression-report.json').exists():
        report['compression'] = json.loads((directory/'compression-report.json').read_text())
    write_json(directory/'体积报告.json',report)
    print(json.dumps(report,ensure_ascii=False)[:500])


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    build(parser.parse_args().directory)
