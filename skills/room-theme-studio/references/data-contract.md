# 创作数据与参考客户端映射

## 创作 JSON v1.2

这是新编辑器的数据约定，不是宣称现有 App 已支持的接口。顶层包括：

- `schemaVersion`: `"1.2"`（读取旧 1.0、1.1 时迁移新增字段），未知主版本拒绝导入并提示。
- `theme`: `id`、`name`、`description`、`palette`，`id` 是本地稳定字符串；正式 `sku` 可为 null。
- `canvas`: `width`、`height`、`backgroundColor`，均为逻辑坐标；原点左上，X 向右、Y 向下。
- `viewport`: `x`、`y`、`zoom`，表示可视区左上在世界坐标的位置与屏幕像素/逻辑单位缩放比。不随图片导出分辨率变动。
- `assets`: 资产数组，每项含唯一 `id`、`name`、`path`、`mimeType`、实际 `pixelWidth/pixelHeight`、`categoryId`（未知为 null）、`source`。路径相对包根目录，禁止绝对路径、`..` 或持久化 blob URL。相同图片可被多个实例引用。
- `objects`: 从后到前绘制的实例数组，每项含唯一 `id`、`name`、`assetId`（纯分组可为 null）、`kind`、`x/y/width/height`、`rotation`、`flipX/flipY`、`opacity`、`visible`、`locked`、`groupId`、`bounds`、`moveArea`、`collisionMode`、`themeOwned`。
- `groups`: 逻辑分组 ID 与名称。成员仍用绝对世界坐标，避免父子坐标混算；移动组时统一改变成员坐标。
- `extensions`: 可选扩展，编辑器应保留未知扩展字段。

实例 `x/y` 是未旋转外框左上；旋转以中心为轴。宽高必须大于零且为有限数，禁止 NaN、Infinity。透明留边属于外框。`bounds={left,top,right,bottom}` 是未翻转素材外框的局部逻辑坐标；`moveArea` 同形但使用全景绝对坐标。`collisionMode` 为 `solid`、`rug`、`pet` 或 `none`。空 `moveArea` 表示仅受创作画布边界约束。禁止用图片 alpha 边界自动冒充真实脚下占地。

创作模式对旋转物件可用变换后占地多边形计算；客户端兼容模式必须使用下面的矩形规则，不能静默混用。JSON 必须附字段说明，不能添加不合法的 JSON 注释。

## V4.3 参考规则

来源：用户于 2026-12-03 提供的开发文档及最新《UI设计与素材制作手册》《后台接口与数据契约(2)》；最新字段、异常样本、角色合并及待确认项见 [开发文档对照](v4.3-development-contract.md)。文档依据参考 Android 实现，4.3 待定事项不能自动升级为正式契约。相关契约已整理在本文件中，不依赖原作者本地文档；有更新文档时重新核对。

- 参考全景为 3750×1624，客户端基准 1875×812、对象比例 0.5。新 V4.3 创作默认 3750×1624、墙地线640；正式主题调整比例或分区时记录差异与适配；编辑器仅支持横向浏览，并完整适应画布高度。
- 参考导出根为 `{suitId,data:[...]}`。对象字段：`categoryId,suitId,centerX,centerY,width,height,boundsLeft,boundsTop,boundsRight,boundsBottom,moveLeft,moveTop,moveRight,moveBottom,contentType,flip,tiers`。
- `centerX=x+width/2`，`centerY=y+height/2`。`tiers` 每项为 `{id,categoryId,content}`，按从后到前顺序。实例顺序映射为 `data[]`，不能按 SKU 或中心 Y 重排。
- 167 是背景，168 沙发，169 床，170 地毯，171 家电，172 墙饰，173 柜子，174 桌椅，175 装饰，201 人物，206–209 宠物，-1 宠物落位，166 整屋商品，187 人物套装商品。其他类别须查证后填。
- 全景占地为 `(x+bounds.left,y+bounds.top,x+bounds.right,y+bounds.bottom)`；普通对象按占地相交和移动区检测。地毯、宠物豁免对象间碰撞但仍检查越界；背景不参与。参考 `flip` 不改变占地数值。新编辑器可提供其他规则，但兼容模式不得擅自改变。
- 初始层序为背景、地毯、后方物品、前方物品；移动时普通组依占地下沿比较，地毯独立组。不能宣称对所有对象每帧按中心 Y 排序就是参考行为。
- 主题根和主题家具使用对应正式主题 SKU，人物与宠物归属为 0。用户另加家具归属为 0，不能给所有物件统一套主题归属。创作编辑器允许编辑所有图层，不模拟商品回收限制来阻止设计者操作。
- 换主题模板通常一个 201 和一个 -1；不直接加入已领养宠物以免重复。多宠物复制同一占位会重叠，预览及验收须说明。
- 参考背景只用 167 首层，墙地独立源图需合成为背景后导出。人物需要真实 PAG 与基模；静态 PNG 不能通过改扩展名变成 PAG。

## 导出边界

始终交付完整创作 JSON。用户要求参考端兼容时另生成 `compat/room.json`、商品映射清单与转换报告，不能把两份数据互相覆盖。

旋转、纵向扩展、多个独立背景层、透明度、未知类别、无正式 SKU、缺 PAG 或缺 URL 等不兼容项逐条列出。缺正式配置时输出明确标识的草稿，禁止伪造可发布状态。不同画布比例不能悄悄拉伸成 3750×1624；先展示等比适配或裁切后果，再确定适配方案。已明确授权适配时继续执行。

本地资源路径只用于本地包；生产 `content` 需要真实发布地址。未经要求不上传资源、不创建商品、不修改价格和拥有关系。


## 最新用户契约补充

2026-11-26 用户取消竖向滑动，并提供完整商品、布局与分类定义。默认交付 scene.json、room.json、product.json、categories.json 和 export-report.json。room.json 严格使用 suitId/data/tiers 字段，解释写入外部文档，不嵌入 _说明。编辑器状态保存在 scene.json。

assets 增加 materialId（当前为素材名称字符串 ID）、remoteUrl（发布 URL）、contentType。工程 assets.id 与 objects.id 保持字符串，各自独立。theme.sku 与 product.id 对应 room.suitId，未知时保留 null，禁止沿用示例 6100、3102 或售价。未发布包使用相对路径并标记 draft，发布前校验 ID、URL、尺寸、占地与变换。

product 字段为 id/category/title/thumbnail/content/pay_type/price/original_price。category=166，is_own 由服务端按账号返回，静态主题资源不预设。Markdown 链接需转换为纯 URL。

人物分类 187 套装、183 连衣裙、181 上衣、182 裤子、184 鞋、188 包、185 发型、186 发饰。宠物分类 193 衣服、191 头饰、194 包、192 面饰。角色节点 201 与宠物落位 -1 属于布局类型，不能用服装商品分类替代。

墙面和地板源图保留可编辑，客户端 167 首层使用二者合成的真实图片。当前作品画布比例变化必须显式适配并验收，不能直接拉伸。

用户最新要求素材 ID 暂用素材名称，详见 [名称 ID 与压缩约定](mobile-package.md)。输出 tiers[].id 为字符串，并声明参考端整数 ID 映射尚待接入。

## 人物与宠物创作扩展

人物、宠物与可切换装扮使用独立 actor-project.json v1.0，见 [角色工作流](actors-and-wardrobe.md)。这是新增创作约定，不改变上述 scene.json 或已有客户端接口。角色 runtime 包须保留全部可切换素材，不能套用家具仅收集当前可见引用的规则。

## 最新空间约束

新工程及本次空间校正采用 [面积与空间规则](spatial-rules.md)，优先于旧默认碰撞规则。每件物体明确墙面/地面/承托面；完整显示框不越出全景；地面占地与墙面安装区不能跨平面；实体占地互斥。地毯承托须显式标记。参考端宠物/地毯豁免与镜像规则见 [V4.3 文档对照](v4.3-development-contract.md)，兼容校验与新创作严格校验分别报告。拖动临时重叠允许且交集标红，提交后的实体占地才须互斥；具体落位和取消流程见空间规则。缺定义的旧工程标记待校准，不自动缩小占地绕过检查。
