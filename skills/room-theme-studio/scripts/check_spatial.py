"""校验矩形摆放区域及可旋转占地；面积单位为逻辑像素平方。"""
import argparse
import json
import math
from pathlib import Path
from PIL import Image


def area(poly):
    """鞋带公式计算凸多边形面积，空交集为零。"""
    return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(poly,poly[1:]+poly[:1])))/2 if poly else 0


def cross(a,b,p):
    return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])


def intersection(subject,clip):
    """凸多边形裁剪；先统一方向，避免翻转导致内外侧反转。"""
    signed=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(clip,clip[1:]+clip[:1]))
    if signed<0: clip=list(reversed(clip))
    out=subject[:]
    for a,b in zip(clip,clip[1:]+clip[:1]):
        old=out;out=[]
        if not old: break
        prev=old[-1];dp=cross(a,b,prev)
        for cur in old:
            dc=cross(a,b,cur)
            if (dc>=0)!=(dp>=0):
                t=dp/(dp-dc);out.append((prev[0]+t*(cur[0]-prev[0]),prev[1]+t*(cur[1]-prev[1])))
            if dc>=0:out.append(cur)
            prev,dp=cur,dc
    return out


def rectangle(r):
    """拒绝无穷、倒置或退化的区域。"""
    l,t,r,b=[float(r[k]) for k in ('left','top','right','bottom')]
    if not all(map(math.isfinite,(l,t,r,b))) or l>=r or t>=b:raise ValueError('无效矩形')
    return [(l,t),(r,t),(r,b),(l,b)]


def transform(poly,o):
    """以对象中心翻转、旋转，然后转换到全景坐标。"""
    w,h=o['width'],o['height'];rad=math.radians(o.get('rotation',0));c,s=math.cos(rad),math.sin(rad)
    result=[]
    for x,y in poly:
        x=(x-w/2)*(-1 if o.get('flipX') else 1);y=(y-h/2)*(-1 if o.get('flipY') else 1)
        result.append((o['x']+w/2+x*c-y*s,o['y']+h/2+x*s+y*c))
    return result


def contained(p,q):
    return area(p)-area(intersection(p,q))<=1e-6


def check(scene,base):
    """返回可审计报告；缺定义或未支持的承托关系均阻止通过。"""
    report={'valid':False,'unit':'logical-pixel-squared','objects':[],'errors':[],'regions':[]};errors=report['errors']
    spatial=scene.get('extensions',{}).get('spatial',{})
    if spatial.get('version')!='1.0' or spatial.get('boundaryMode')!='display-box':
        errors.append({'code':'missing-spatial-definition'});return report
    canvas=rectangle(dict(left=0,top=0,right=scene['canvas']['width'],bottom=scene['canvas']['height']))
    regions={};placements=spatial.get('placements',{});assets={a['id']:a for a in scene['assets']};items=[];seen=set()
    for r in spatial.get('regions',[]):
        if r['id'] in regions:raise ValueError('区域 ID 重复')
        poly=rectangle(r['rect'])
        if r['surface'] not in ('wall','floor') or not contained(poly,canvas):raise ValueError('区域类型或边界无效')
        for old in regions.values():
            if area(intersection(poly,old['poly']))>1e-6:errors.append({'code':'region-overlap','ids':[r['id'],old['id']]})
        regions[r['id']]=dict(r,poly=poly)
    for o in scene['objects']:
        oid=o['id']
        try:
            if oid in seen:raise ValueError('对象 ID 重复')
            seen.add(oid)
            if not all(math.isfinite(o[k]) for k in ('x','y','width','height')) or not math.isfinite(o.get('rotation',0)):raise ValueError('非有限几何')
            w,h=o['width'],o['height'];local=rectangle(dict(left=0,top=0,right=w,bottom=h));foot=rectangle(o['bounds'])
            if not contained(foot,local):raise ValueError('占地超出局部外框')
            box=transform(local,o);foot=transform(foot,o);p=placements[oid]
            if not contained(box,canvas):errors.append({'code':'outside-scene','id':oid})
            role=p['role'];surface=p['surface']
            if role=='background':
                if surface!='architecture':raise ValueError('背景平面无效')
            else:
                if role not in ('solid','underlay') or surface not in ('wall','floor'):raise ValueError('未知或暂不支持的摆放关系')
                r=regions[p['regionId']]
                if r['surface']!=surface:raise ValueError('物体平面与区域不一致')
                if not contained(foot,r['poly']) or surface=='wall' and not contained(box,r['poly']):errors.append({'code':'outside-placement-region','id':oid})
                if o.get('moveArea') and not contained(foot,rectangle(o['moveArea'])):errors.append({'code':'outside-move-area','id':oid})
                if o.get('visible',True):items.append((o,p,foot))
            asset=assets[o['assetId']];path=(base/asset['path']).resolve()
            if not path.is_relative_to(base.resolve()):raise ValueError('资源路径越界')
            with Image.open(path) as image:
                hist=image.convert('RGBA').getchannel('A').histogram();factor=w*h/(image.width*image.height)
            report['objects'].append(dict(id=oid,displayArea=w*h,visualArea=sum(i*n/255 for i,n in enumerate(hist))*factor,silhouetteArea=sum(hist[16:])*factor,footprintArea=area(foot),physicalAreaM2=None))
        except (KeyError,ValueError,TypeError,OSError) as e:errors.append({'code':'invalid-object','id':oid,'detail':str(e)})
    conflicted=set()
    for n,(a,pa,fa) in enumerate(items):
        for b,pb,fb in items[n+1:]:
            if pa['regionId']!=pb['regionId'] or {pa['role'],pb['role']}=={'solid','underlay'}:continue
            overlap=area(intersection(fa,fb))
            if overlap>1e-6:
                errors.append({'code':'collision','ids':[a['id'],b['id']],'overlapArea':overlap})
                if pa['role']=='solid':conflicted.add(pa['regionId'])
    for rid,r in regions.items():
        total=area(r['poly']);invalid=rid in conflicted or bool(errors)
        used=None if invalid else sum(area(f) for _,p,f in items if p['regionId']==rid and p['role']=='solid')
        report['regions'].append(dict(id=rid,availableArea=total,occupiedArea=used,freeArea=None if used is None else total-used,occupancyRatio=None if used is None else used/total))
    report['valid']=not errors;return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('scene',type=Path);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    try:report=check(json.loads(args.scene.read_text()),args.scene.parent)
    except (ValueError,KeyError,TypeError,OSError) as e:report={'valid':False,'errors':[{'code':'invalid-scene','detail':str(e)}]}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2));print('PASS' if report['valid'] else 'FAIL');raise SystemExit(0 if report['valid'] else 1)
