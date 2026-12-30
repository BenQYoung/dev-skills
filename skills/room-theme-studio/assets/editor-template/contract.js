// 分类字典来自用户提供的素材契约，商品、素材、实例分别保留各自的 ID。
const categories = {
  decoration: {166:'主题',167:'墙面',168:'沙发',169:'床',170:'地毯',171:'家电',172:'墙面挂饰',173:'柜子',174:'桌椅',175:'装饰'},
  person: {187:'套装',183:'连衣裙',181:'上衣',182:'裤子',184:'鞋',188:'包',185:'发型',186:'发饰'},
  pet: {193:'衣服',191:'头饰',194:'包',192:'面饰'}
};
const categoryDefaults = {wall:167,floor:167,beam:175,rail:175,stair:175,bed:169,sofa:168,table:174,rug:170,plant:175,lamp:175,cabinet:173,shelf:173,chair:174,dining:174,kitchen:173};

/** 旧工程迁移只增加缺失业务字段，保留用户摆位、素材和扩展数据。 */
function migrateContract(project) {
  if (!['1.0','1.1','1.2'].includes(project.schemaVersion)) throw Error('不支持的场景版本');
  project.schemaVersion = '1.2';
  project.canvas.scrollAxis = 'horizontal';
  project.theme.sku ??= null;
  project.product ??= {id:project.theme.sku,category:166,title:project.theme.name,thumbnail:null,content:null,pay_type:null,price:null,original_price:null};
  project.viewport.axis = 'horizontal';
  for (const asset of project.assets) {
    asset.categoryId ??= categoryDefaults[asset.id] ?? null;
    asset.materialId ??= uniqueMaterialName(project,asset.name,asset.id);
    asset.idMode ??= typeof asset.materialId === 'string' ? 'name' : 'sku';
    asset.remoteUrl ??= null;
    asset.contentType ??= 'image';
  }
  project.backgroundMaterialId ??= project.theme.name+'-背景';
  project.backgroundRemoteUrl ??= null;
  project.extensions ??= {};
  return project;
}

/** 导出客户端白名单字段。缺少上线配置时保留 null，并明确标记为草稿。 */
function runtimeContract(project) {
  const issues = [];
  const missing = (field,message)=>issues.push({field,message});
  const normalize = value => {
    if (!value) return null;
    const markdown = value.match(/^\[[^\]]*\]\(([^)]+)\)$/);
    return markdown ? markdown[1] : value;
  };
  const suitId = project.theme.sku;
  if(project.assets.some(a=>typeof a.materialId==='string'))missing('materialId','当前素材 ID 使用名称字符串，参考客户端整数 ID 需要名称到 SKU 的映射');
  if (!Number.isInteger(suitId) || suitId < 0) missing('suitId','需要配置主题商品 ID，DIY 房可填 0');
  const product = {...project.product,id:suitId,category:166,title:project.product.title||project.theme.name};
  for (const key of ['thumbnail','content']) product[key] = normalize(product[key]);
  for (const key of ['id','thumbnail','content','pay_type','price','original_price']) {
    if (product[key] == null) missing('product.'+key,'待配置');
  }
  // is_own 是账号状态，只在接口回包中提供，主题静态配置不预设拥有关系。
  delete product.is_own;
  const data = [];
  const {width,height} = project.canvas;
  if(width!==3750||height!==1624) missing('canvas','当前作品为 '+width+'×'+height+'，参考客户端要求 3750×1624，需在接入时确认画布适配');
  const background = project.objects.filter(o=>o.visible&&['wall','floor'].includes(o.kind));
  const remaining = project.objects.filter(o=>o.visible&&!background.includes(o));
  if(background.length) {
    data.push({categoryId:167,suitId,centerX:width/2,centerY:height/2,width,height,boundsLeft:0,boundsTop:0,boundsRight:width,boundsBottom:height,moveLeft:0,moveTop:0,moveRight:width,moveBottom:height,contentType:'image',flip:false,tiers:[{id:project.backgroundMaterialId,categoryId:167,content:normalize(project.backgroundRemoteUrl)||(project.backgroundPath || 'assets/room-background.webp')}]});
    if(!project.backgroundMaterialId)missing('backgroundMaterialId','背景素材 ID 待配置');
    if(!project.backgroundRemoteUrl)missing('backgroundRemoteUrl','背景当前为包内路径，发布时配置真实资源 URL');
  }
  for(const o of remaining) {
    const asset=project.assets.find(a=>a.id===o.assetId);
    const area=o.moveArea||{left:0,top:0,right:width,bottom:height};
    const node={categoryId:asset.categoryId,suitId:o.themeOwned?suitId:0,centerX:o.x+o.width/2,centerY:o.y+o.height/2,width:o.width,height:o.height,boundsLeft:o.bounds.left,boundsTop:o.bounds.top,boundsRight:o.bounds.right,boundsBottom:o.bounds.bottom,moveLeft:area.left,moveTop:area.top,moveRight:area.right,moveBottom:area.bottom,contentType:asset.contentType,flip:o.flipX,tiers:[{id:asset.materialId,categoryId:asset.categoryId,content:normalize(asset.remoteUrl)||asset.path}]};
    data.push(node);
    if(!asset.materialId)missing(o.id+'.tiers.id','素材 '+asset.name+' 的业务 ID 待配置');
    if(asset.categoryId==null)missing(o.id+'.categoryId','分类待配置');
    if(!asset.remoteUrl)missing(o.id+'.tiers.content','当前使用包内图片，发布时配置真实资源 URL');
    if(o.rotation||o.flipY||o.opacity!==1)missing(o.id,'旋转、垂直翻转或透明度需要烘焙至独立素材后发布');
    if(o.collisionMode==='none')missing(o.id+'.collisionMode','当前免碰撞标记属于编辑器，参考客户端按 categoryId 判定，需要复核占地');
    if(o.bounds.left>o.bounds.right||o.bounds.top>o.bounds.bottom)missing(o.id+'.bounds','占地框四边顺序错误');
    if(area.left>area.right||area.top>area.bottom)missing(o.id+'.move','移动框四边顺序错误');
  }
  missing('roles','当前包仅包含装修素材，人物 201 的真实基模及宠物 -1 落位需要接入时配置');
  return {room:{suitId,data},product,report:{status:issues.length?'draft':'ready',issues,sourceSchemaVersion:project.schemaVersion,coordinateSystem:{width,height,origin:'top-left',scrollAxis:'horizontal'},editorProject:'scene.json'}};
}

/** 名称 ID 只在导入或迁移时创建，之后重命名展示文字不改变引用。 */
function uniqueMaterialName(project, name, exceptId=null) {
  const stem=name.trim()||'未命名素材';
  const occupied=new Set(project.assets.filter(a=>a.id!==exceptId).map(a=>a.materialId));
  let candidate=stem, suffix=2;
  while(occupied.has(candidate))candidate=stem+'-'+suffix++;
  return candidate;
}
