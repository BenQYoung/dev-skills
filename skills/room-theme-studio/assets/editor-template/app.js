// 记录初始页面模板，导出时替换初始数据，确保离线编辑器能打开最新场景。
const $=id=>document.getElementById(id);
const template=document.documentElement.cloneNode(true);
const initial=JSON.parse($('payload').textContent);
let scene=initial.scene, files=initial.files, images={}, selected=null, mode='pick', space=false;
const history=[], future=[], pointers=new Map();
const canvas=$('canvas'), ctx=canvas.getContext('2d'), uid=()=>crypto.randomUUID();
let origin,gesture=null,dirty=false,keepRatio=true;
function note(message){$('status').textContent=message}
function mark(){dirty=true;note('有未保存的修改')}
function remember(){history.push(JSON.stringify(scene));if(history.length>50)history.shift();future.length=0;mark()}
function safe(fn){return async(...args)=>{try{await fn(...args)}catch(error){note(error.message);alert(error.message)}}}
function obj(){return scene.objects.find(o=>o.id===selected)}
function picture(url){return new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error('图片损坏，无法打开'));im.src=url})}
function readData(blob){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('文件读取失败'));r.readAsDataURL(blob)})}
function frame(){return canvas.getBoundingClientRect()}
function view(){return scene.viewport}
function fitRatio(){const f=frame();return Math.min(f.width/scene.canvas.width,f.height/scene.canvas.height)}
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
// 浏览高度始终完整显示，纵向仅由适配留白决定，滚动只改变横坐标。
function bound(){
 const v=view(),f=frame();
 const maximum=f.height/scene.canvas.height;
 v.zoom=clamp(v.zoom,Math.min(.02,fitRatio()),maximum);
 const limit=scene.canvas.width-f.width/v.zoom;
 v.x=limit<0?limit/2:clamp(v.x,0,limit);
 v.y=(scene.canvas.height-f.height/v.zoom)/2;
}

function point(e){const f=frame();return {x:e.clientX-f.left,y:e.clientY-f.top}}
function world(p){const v=view();return {x:v.x+p.x/v.zoom,y:v.y+p.y/v.zoom}}
function placeZoom(z,p,w=world(p)){const v=view();v.zoom=clamp(z,Math.min(.02,fitRatio()),4);v.x=w.x-p.x/v.zoom;v.y=w.y-p.y/v.zoom;draw()}
function center(){const f=frame();return {x:f.width/2,y:f.height/2}}
function transform(c,o){c.translate(o.x+o.width/2,o.y+o.height/2);c.rotate(o.rotation*Math.PI/180);c.scale(o.flipX?-1:1,o.flipY?-1:1)}
function paint(c,editing){
 c.save();c.fillStyle=scene.canvas.backgroundColor;c.fillRect(0,0,scene.canvas.width,scene.canvas.height);c.beginPath();c.rect(0,0,scene.canvas.width,scene.canvas.height);c.clip();
 for(const o of scene.objects){if(!o.visible)continue;const im=images[o.assetId];if(!im)continue;c.save();transform(c,o);c.globalAlpha=o.opacity;c.drawImage(im,-o.width/2,-o.height/2,o.width,o.height);c.restore()}
 if(editing&&obj()){const o=obj();c.save();transform(c,o);c.strokeStyle='#44664f';c.lineWidth=2/view().zoom;c.setLineDash([6/view().zoom,3/view().zoom]);c.strokeRect(-o.width/2,-o.height/2,o.width,o.height);c.restore()}c.restore()
}
function draw(){bound();const f=frame(),d=devicePixelRatio||1;
 if(canvas.width!==Math.round(f.width*d)||canvas.height!==Math.round(f.height*d)){canvas.width=Math.round(f.width*d);canvas.height=Math.round(f.height*d)}
 ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,f.width,f.height);ctx.save();ctx.scale(view().zoom,view().zoom);ctx.translate(-view().x,-view().y);paint(ctx,true);ctx.restore();
 $('scale').textContent=Math.round(view().zoom*100)+'%';$('pan').classList.toggle('active',mode==='pan');$('pick').classList.toggle('active',mode==='pick')
}
function button(label,act){const b=document.createElement('button');b.textContent=label;b.onclick=act;return b}
function option(label,value){return new Option(label,value)}
function bounds(o){return [o.x+o.bounds.left,o.y+o.bounds.top,o.x+o.bounds.right,o.y+o.bounds.bottom]}
function issue(o){const b=bounds(o),m=o.moveArea||{left:0,top:0,right:scene.canvas.width,bottom:scene.canvas.height};
 if(b[0]<m.left||b[1]<m.top||b[2]>m.right||b[3]>m.bottom)return '占地超出移动区域';
 if(o.collisionMode==='solid'&&scene.objects.some(t=>{if(t===o||!t.visible||t.collisionMode!=='solid')return false;const q=bounds(t);return b[0]<q[2]&&b[2]>q[0]&&b[1]<q[3]&&b[3]>q[1]}))return '占地与其他家具相交';return ''}
function refresh(){
 const list=$('layers');list.replaceChildren(option('选择物件',''),...scene.objects.slice().reverse().map(o=>option((o.locked?'🔒 ':'')+o.name,o.id)));list.value=selected||'';
 const lib=$('library');lib.replaceChildren();for(const a of scene.assets){const b=button(a.name,()=>insert(a));const im=new Image();im.src=files[a.path];b.prepend(im);lib.append(b)}
 renderProduct();inspect();draw();$('undo').disabled=!history.length;$('redo').disabled=!future.length
}
function inspect(){
 const el=$('inspect'),o=obj();el.replaceChildren();if(!o)return;
 const grid=document.createElement('p');grid.className='props';el.append(grid);
 function field(parent,key,title,type='number',host=grid){const label=document.createElement('label'),input=document.createElement('input');input.type=type;input.value=parent[key]??'';label.append(title,input);host.append(label);input.onchange=()=>{if(key==='materialId'&&(!input.value.trim()||scene.assets.some(a=>a!==parent&&a.materialId===input.value.trim()))){alert('素材 ID 必须非空且唯一');inspect();return}let val=type==='number'?(input.value===''&&['categoryId'].includes(key)?null:Number(input.value)):input.value;if(type==='number'&&val!==null&&(!Number.isFinite(val)||(['height','width'].includes(key)&&val<=0))){inspect();return}remember();if(key==='opacity')val=clamp(val,0,1);if(['width','height'].includes(key)){const ratio=val/o[key];for(const side of key==='width'?['left','right']:['top','bottom'])o.bounds[side]*=ratio}if(keepRatio&&['width','height'].includes(key)){
 const other=key==='width'?'height':'width',ratio=val/o[key];o[other]*=ratio;
 for(const side of other==='width'?['left','right']:['top','bottom'])o.bounds[side]*=ratio
 }parent[key]=val;refresh()}}
 field(o,'name','名称','text');for(const [k,n] of Object.entries({x:'横坐标',y:'纵坐标',width:'宽',height:'高',rotation:'角度',opacity:'透明度'}))field(o,k,n);
 const row=document.createElement('div');row.className='row';el.append(row);
 row.append(button(keepRatio?'等比缩放 ✓':'自由缩放',()=>{keepRatio=!keepRatio;inspect()}));
 function action(n,fn){row.append(button(n,()=>{remember();fn();refresh()}))}
 for(const [k,n] of [['flipX','水平翻转'],['flipY','垂直翻转'],['visible',o.visible?'隐藏':'显示'],['locked',o.locked?'解除拖动锁':'锁定拖动']])action(n,()=>o[k]=!o[k]);
 for(const [n,delta] of [['上移一层',1],['下移一层',-1]])action(n,()=>{const i=scene.objects.indexOf(o);scene.objects.splice(i,1);scene.objects.splice(clamp(i+delta,0,scene.objects.length),0,o)});
 action('复制',()=>{const copy=structuredClone(o);copy.id=uid();copy.x+=24;copy.y+=24;scene.objects.push(copy);selected=copy.id});
 action('删除',()=>{scene.objects.splice(scene.objects.indexOf(o),1);selected=null});
 const replace=button('替换此件图片',()=>{const f=document.createElement('input');f.type='file';f.accept='image/png,image/jpeg,image/webp';f.onchange=safe(async()=>{const a=await importImage(f.files[0]);o.assetId=a.id;refresh()});f.click()});row.append(replace);
 const detail=document.createElement('details');detail.innerHTML='<summary>分组、分类与摆放范围</summary>';el.append(detail);
 const a=scene.assets.find(a=>a.id===o.assetId);field(a,'categoryId','素材分类');
 field(a,'materialId','素材名称 ID','text');field(a,'remoteUrl','资源 URL','text');
const gid=document.createElement('input');gid.placeholder='组名，留空取消';gid.value=scene.groups.find(g=>g.id===o.groupId)?.name||'';detail.append(gid);gid.onchange=()=>{remember();let group=scene.groups.find(g=>g.name===gid.value);if(!group&&gid.value){group={id:uid(),name:gid.value};scene.groups.push(group)}o.groupId=group?.id||null;refresh()};
 for(const [key,name] of [['bounds','局部占地'],['moveArea','可移动区域']]){const box=document.createElement('div');box.className='props';detail.append(name,box);if(o[key])for(const [s,n] of Object.entries({left:'左',top:'上',right:'右',bottom:'下'}))field(o[key],s,n,'number',box)}
 const warn=issue(o);if(warn){const p=document.createElement('p');p.textContent=warn;el.append(p)}
}
function insert(a){remember();const sample=scene.objects.find(o=>o.assetId===a.id);const w=sample?.width||Math.min(a.pixelWidth,540),h=w*a.pixelHeight/a.pixelWidth,c=world(center());
 const o={id:uid(),assetId:a.id,name:a.name,kind:'decor',x:c.x-w/2,y:c.y-h/2,width:w,height:h,rotation:0,flipX:false,flipY:false,opacity:1,visible:true,locked:false,groupId:null,bounds:{left:w*.12,top:h*.88,right:w*.88,bottom:h},moveArea:{left:0,top:0,right:scene.canvas.width,bottom:scene.canvas.height},collisionMode:'solid',themeOwned:false};scene.objects.push(o);selected=o.id;refresh()}
async function importImage(blob){
 if(!blob||!['image/png','image/jpeg','image/webp'].includes(blob.type)||blob.size>24e6)throw Error('请选择 24 MB 以内的 PNG、JPEG 或 WebP');
 const original=await picture(await readData(blob));
 if(original.width*original.height>32e6)throw Error('图片像素过大');
 const scale=Math.min(1,960/Math.max(original.width,original.height));
 const surface=document.createElement('canvas');surface.width=Math.round(original.width*scale);surface.height=Math.round(original.height*scale);
 surface.getContext('2d').drawImage(original,0,0,surface.width,surface.height);
 const compressed=await canvasBlob(surface,'image/webp',.84);
 const data=await readData(compressed),im=await picture(data);
 const id=uid(),path='assets/'+id+(compressed.type==='image/webp'?'.webp':'.png');
 const name=blob.name.replace(/\.[^.]+$/,'');
 const a={id,path,name,materialId:uniqueMaterialName(scene,name),idMode:'name',mimeType:compressed.type,
   pixelWidth:im.width,pixelHeight:im.height,categoryId:175,source:'用户导入',contentType:'image',remoteUrl:null};
 remember();scene.assets.push(a);images[id]=im;files[path]=data;return a;

}
// 用与绘图相同的变换做命中检测，让倾斜楼梯的透明区域仍可选中后方家具。
const probe=document.createElement('canvas');probe.width=probe.height=1;const probeCtx=probe.getContext('2d',{willReadFrequently:true});
function hit(w){return scene.objects.slice().reverse().find(o=>{if(!o.visible||o.locked)return false;
 const rad=-o.rotation*Math.PI/180,dx=w.x-o.x-o.width/2,dy=w.y-o.y-o.height/2;
 const u=(dx*Math.cos(rad)-dy*Math.sin(rad))*(o.flipX?-1:1)/o.width+.5,v=(dx*Math.sin(rad)+dy*Math.cos(rad))*(o.flipY?-1:1)/o.height+.5;
 if(u<0||u>=1||v<0||v>=1)return false;const im=images[o.assetId];probeCtx.clearRect(0,0,1,1);probeCtx.drawImage(im,Math.floor(im.width*u),Math.floor(im.height*v),1,1,0,0,1,1);return probeCtx.getImageData(0,0,1,1).data[3]>20})}
function pinch(){const [a,b]=[...pointers.values()];return {mid:{x:(a.x+b.x)/2,y:(a.y+b.y)/2},distance:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))}}
canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);const p=point(e);pointers.set(e.pointerId,p);
 if(pointers.size===2){const m=pinch();gesture={kind:'pinch',start:m.distance,zoom:view().zoom,anchor:world(m.mid)};return}
 const o=!space&&mode==='pick'&&hit(world(p));gesture={kind:o?'item':'camera',last:p,saved:false};if(o){selected=o.id;refresh()}};
canvas.onpointermove=e=>{if(!pointers.has(e.pointerId)||!gesture)return;const p=point(e);pointers.set(e.pointerId,p);
 if(gesture.kind==='pinch'&&pointers.size>=2){const m=pinch();placeZoom(gesture.zoom*m.distance/gesture.start,m.mid,gesture.anchor);mark();return}
 const dx=(p.x-gesture.last.x)/view().zoom,dy=(p.y-gesture.last.y)/view().zoom;gesture.last=p;
 if(gesture.kind==='item'&&obj()){if(!gesture.saved){remember();gesture.saved=true}const o=obj();for(const t of scene.objects)if(t===o||(o.groupId&&t.groupId===o.groupId&&!t.locked)){t.x+=dx;t.y+=dy}}
 else{view().x-=dx;mark()}draw()};
canvas.onpointerup=canvas.onpointercancel=e=>{pointers.delete(e.pointerId);gesture=pointers.size?{kind:'camera',last:[...pointers.values()][0]}:null;refresh()};
canvas.onwheel=e=>{
 e.preventDefault();
 if(e.ctrlKey||e.metaKey)placeZoom(view().zoom*Math.exp(-clamp(e.deltaY,-160,160)*.003),point(e));
 else {view().x+=(e.deltaX||e.deltaY)/view().zoom;draw()}
 mark();
};
window.onkeydown=e=>{if(/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;if(e.code==='Space'){e.preventDefault();space=true}if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='z'){e.preventDefault();(e.shiftKey?$('redo'):$('undo')).click()}};
window.onkeyup=()=>space=false;window.onblur=()=>{space=false;pointers.clear();gesture=null};
$('pick').onclick=()=>{mode='pick';draw()};$('pan').onclick=()=>{mode='pan';draw()};
for(const [id,ratio] of [['plus',1.3],['minus',1/1.3]])$(id).onclick=()=>{placeZoom(view().zoom*ratio,center());mark()};
$('actual').onclick=()=>{placeZoom(1,center());mark()};$('fit').onclick=()=>{Object.assign(view(),{zoom:fitRatio(),x:0,y:0});draw();mark()};
$('home').onclick=()=>{Object.assign(view(),origin);draw();mark()};
$('layers').onchange=e=>{selected=e.target.value;refresh()};
for(const [id,from,to] of [['undo',history,future],['redo',future,history]])$(id).onclick=()=>{if(from.length){to.push(JSON.stringify(scene));scene=JSON.parse(from.pop());mark();refresh()}};
$('add').onclick=()=>$('upload').click();$('upload').onchange=safe(async e=>{for(const f of e.target.files)await importImage(f);e.target.value='';refresh()});
$('stage').ondragover=e=>e.preventDefault();$('stage').ondrop=safe(async e=>{e.preventDefault();for(const f of e.dataTransfer.files)insert(await importImage(f))});
function download(blob,name){const a=document.createElement('a');const url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
const pretty=value=>JSON.stringify(value,null,2);
$('json').onclick=()=>download(new Blob([pretty(scene)],{type:'application/json'}),'scene.json');
$('room').onclick=()=>download(new Blob([pretty(runtimeContract(scene).room)],{type:'application/json'}),'room.json');
function embedded(sc,assets){const root=template.cloneNode(true);root.querySelector('#payload').textContent=JSON.stringify({scene:sc,files:assets}).replace(/</g,'\\u003c');return '<!doctype html>'+root.outerHTML}
async function sha(blob){const digest=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());return Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('')}
const guide='本包 scene.json 为编辑工程，room.json 为客户端布局草稿，product.json 为主题商品，categories.json 为分类字典，export-report.json 列出待配置项。画布仅横向浏览并完整适应高度。打开 editor/index.html 即可离线编辑。选择图层后拖动或调整属性。点击素材可重复放置，导入图片后保存主题 ZIP 可携带所有图片。JSON 仅含布局，使用匹配的主题包提供素材。x、y 是左上世界坐标，bounds 是局部占地，moveArea 是全景范围。场景按 objects 顺序从后向前绘制。类别为空表示待映射。';
/** 运行时包按布局引用去重收集，编辑包保留素材库及可重开编辑器。 */
async function exportPackage(mobile) {
  const zip=new JSZip(),manifest=[],active={};
  const add=async(path,blob)=>{
    zip.file(path,await blob.arrayBuffer());
    manifest.push({path,bytes:blob.size,sha256:await sha(blob)});
  };
  const background=await backgroundBlob();
  scene.backgroundPath='assets/room-background.'+(background.type==='image/webp'?'webp':'jpg');
  const exported=runtimeContract(scene);
  const wanted=new Set();
  for(const node of exported.room.data)for(const tier of node.tiers){
    if(node.categoryId===167){tier.content=scene.backgroundPath;continue}
    const asset=scene.assets.find(a=>a.materialId===tier.id);
    if(asset){tier.content=asset.path;wanted.add(asset.path)}
  }
  for(const a of scene.assets){
    active[a.path]=files[a.path];
    if(!mobile||wanted.has(a.path))await add(a.path,await(await fetch(files[a.path])).blob());
  }
  await add(scene.backgroundPath,background);
  await add('room.json',new Blob([pretty(exported.room)]));
  await add('product.json',new Blob([pretty(exported.product)]));
  await add('export-report.json',new Blob([pretty(exported.report)]));
  await add('categories.json',new Blob([pretty(categories)]));
  if(!mobile){
    await add('scene.json',new Blob([pretty(scene)]));
    await add('USAGE.md',new Blob([guide]));
    await add('editor/index.html',new Blob([embedded(scene,active)]));
    const preview=document.createElement('canvas');
    const scale=Math.min(1,1280/scene.canvas.width);
    preview.width=Math.round(scene.canvas.width*scale);preview.height=Math.round(scene.canvas.height*scale);
    const pc=preview.getContext('2d');pc.scale(scale,scale);paint(pc,false);
    await add('previews/panorama.jpg',await canvasBlob(preview,'image/jpeg',.86));
  }
  const bitmapAssets=scene.assets.filter(a=>wanted.has(a.path));
  const sizeReport={kind:mobile?'mobile':'editor',targetZipBytes:5*1024*1024,
    estimatedRuntimeRGBABytes:bitmapAssets.reduce((sum,a)=>sum+a.pixelWidth*a.pixelHeight*4,0)+backgroundWidth()*Math.round(scene.canvas.height*backgroundWidth()/scene.canvas.width)*4,
    note:'RGBA 估算不包含 GPU 纹理、解码临时缓冲和框架开销'};
  await add('size-report.json',new Blob([pretty(sizeReport)]));
  zip.file('manifest.json',pretty({files:manifest}));
  const blob=await zip.generateAsync({type:'blob',compression:'DEFLATE',compressionOptions:{level:6}});
  download(blob,scene.theme.id+(mobile?'-mobile.zip':'-editor.zip'));
  if(!mobile)dirty=false;
  note((mobile?'手机包':'编辑工程')+'已导出 '+(blob.size/1048576).toFixed(2)+' MB'+(mobile&&blob.size>5*1048576?'，超过 5 MB 目标':''));
}
function canvasBlob(surface,type,quality){
  return new Promise((resolve,reject)=>surface.toBlob(blob=>blob?resolve(blob):reject(Error('图片压缩失败')),type,quality));
}
function backgroundWidth(){return Math.min(1875,scene.canvas.width)}
async function backgroundBlob(){
  const surface=document.createElement('canvas'),scale=backgroundWidth()/scene.canvas.width;
  surface.width=backgroundWidth();surface.height=Math.round(scene.canvas.height*scale);
  const c=surface.getContext('2d');c.scale(scale,scale);c.fillStyle=scene.canvas.backgroundColor;c.fillRect(0,0,scene.canvas.width,scene.canvas.height);
  for(const o of scene.objects.filter(o=>o.visible&&['wall','floor'].includes(o.kind))){
    c.save();transform(c,o);c.globalAlpha=o.opacity;c.drawImage(images[o.assetId],-o.width/2,-o.height/2,o.width,o.height);c.restore();
  }
  const encoded=await canvasBlob(surface,'image/webp',.84);
  return encoded.type==='image/webp'?encoded:canvasBlob(surface,'image/jpeg',.86);
}

function validate(sc){if(!['1.0','1.1','1.2'].includes(sc.schemaVersion))throw Error('不支持的场景版本');
 const unique=(xs)=>new Set(xs).size===xs.length;
 if(!Array.isArray(sc.assets)||!Array.isArray(sc.objects)||!Array.isArray(sc.groups)||!unique(sc.assets.map(a=>a.id))||!unique(sc.assets.map(a=>a.path))||!unique(sc.objects.map(o=>o.id)))throw Error('素材或物件列表无效');
 if(![sc.canvas.width,sc.canvas.height].every(n=>Number.isInteger(n)&&n>0&&n<=12000)||sc.canvas.width*sc.canvas.height>32e6||![sc.viewport.x,sc.viewport.y,sc.viewport.zoom].every(Number.isFinite)||sc.viewport.zoom<=0)throw Error('画布或视口尺寸无效');
 for(const a of sc.assets)if(!/^assets\/[\w.-]+\.(png|jpe?g|webp)$/i.test(a.path))throw Error('图片路径无效');
 for(const o of sc.objects)if(!sc.assets.some(a=>a.id===o.assetId)||!o.bounds||![o.x,o.y,o.width,o.height,o.rotation,o.opacity,...Object.values(o.bounds)].every(Number.isFinite)||o.width<=0||o.height<=0||o.groupId&&!sc.groups.some(g=>g.id===o.groupId))throw Error('物件坐标或引用无效')}
async function loadScene(sc,assets){validate(sc);migrateContract(sc);const next={};for(const a of sc.assets){if(!assets[a.path])throw Error('缺少图片 '+a.path+'，请先打开含该图片的主题 ZIP');next[a.id]=await picture(assets[a.path])}
 scene=sc;files=assets;images=next;renderProduct();origin={...sc.viewport};history.length=future.length=0;selected=null;refresh();dirty=false;note('已打开')}
async function openFile(file){if(!file)return;if(file.size>220e6)throw Error('主题包超过 220 MB');
 if(file.name.toLowerCase().endsWith('.json'))return loadScene(JSON.parse(await file.text()),files);
 const zip=await JSZip.loadAsync(file);const entries=Object.values(zip.files);if(entries.length>1500||entries.reduce((s,e)=>s+(e._data?.uncompressedSize||0),0)>400e6)throw Error('解压大小超过限制');
 if(!zip.file('scene.json'))throw Error('这是手机资源包。继续编辑请打开编辑工程 ZIP 或 scene.json。');
 const sc=JSON.parse(await zip.file('scene.json').async('text'));validate(sc);const next={};for(const a of sc.assets){const entry=zip.file(a.path);if(!entry)throw Error('缺少图片 '+a.path);next[a.path]=await readData(new Blob([await entry.async('arraybuffer')],{type:a.mimeType}))}await loadScene(sc,next)}
async function busy(fn){document.body.inert=true;try{await fn()}finally{document.body.inert=false}}
$('open').onclick=()=>$('source').click();$('source').onchange=safe(async e=>{const f=e.target.files[0];e.target.value='';await busy(()=>openFile(f))});
$('zip').onclick=safe(()=>busy(()=>exportPackage(false)));$('mobile').onclick=safe(()=>busy(()=>exportPackage(true)));new ResizeObserver(draw).observe($('stage'));safe(()=>loadScene(scene,files))();

/** 商品信息与素材引用分开编辑，未知业务值允许保留空值。 */
function renderProduct(){
 const panel=$('productFields');panel.replaceChildren();
 const fields=[['主题 ID',scene.theme,'sku','number'],['主题名称',scene.product,'title','text'],['缩略图 URL',scene.product,'thumbnail','text'],['布局 URL',scene.product,'content','text'],['支付类型',scene.product,'pay_type','number'],['售价',scene.product,'price','number'],['原价',scene.product,'original_price','number'],['背景素材 ID',scene,'backgroundMaterialId','text'],['背景资源 URL',scene,'backgroundRemoteUrl','text']];
 for(const [title,parent,key,type] of fields){const label=document.createElement('label'),input=document.createElement('input');input.type=type;input.value=parent[key]??'';label.append(title,input);panel.append(label);
 input.onchange=()=>{const value=input.value===''?null:type==='number'?Number(input.value):input.value;if(type==='number'&&value!==null&&(!Number.isInteger(value)||value<0)){renderProduct();return}remember();parent[key]=value;if(key==='sku')scene.product.id=value;refresh()};
 }
}
