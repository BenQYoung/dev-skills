# StressReliefDoll前端打包

以下为协议V1的查找指引；当前工程源码优先，不假定机器绝对目录、模型数量或版本号。

按需读取：
- docs/operations/3D新模型制作与交付指南.md
- tools/doll_3d_demo/model_packages/README.md
- tools/doll_3d_demo/scripts/package_models.mjs及package_models.py
- tools/doll_3d_demo/assets/web/model/model_loader.js
- tools/doll_3d_demo/assets/web/interaction/material_response.js
- lib/features/doll_3d/models/doll_3d_catalog.dart
- docs/inputs/3d-action-config.md（需要动作入口时）

缺少文档时从实际打包器、加载器及现有ZIP核对，不凭本参考创造字段。

GLB制作源放在tools/doll_3d_demo/assets/web/models，模型注册在model_loader.js的samples。responseParameters决定默认响应，contactResponses按真实GLB材质名匹配；复杂分层interaction.response可能覆盖默认参数。视觉materialOverrides只允许当前加载器支持的属性。category不是后端一级/二级业务分类。

可以参考Apple黏土裂皮保形、Orange果冻回弹、Penguin软胶和Burger分材质接触，但按实际新模型拓扑、比例和材质调整，不能原样复制全部配置。当前表面分层与局部形变不能自动扩展为完整体积物理。

在仓库根目录使用现有生成器：

```bash
node tools/doll_3d_demo/scripts/package_models.mjs
```

它需要兼容的Node（使用node:module registerHooks）与Python3，处理登记的整个清单。先检查输入和未提交状态，构建后检查差异，不覆盖无关修改。必要时在独立临时输出运行已确认支持的参数，不能编造CLI选项。

普通包：
```text
manifest.json
config.json
resources/models/ModelId.glb
```

没有额外外层目录，不附引擎JS、HTML、源工程或文档。manifest登记modelId/revision/schemaVersion/minRuntimeVersion/engineKey/entry/config/resources；resources的键为不含resources/前缀的资源相对路径，值为解压字节数。entry指App固定适配器，不代表ZIP中放HTML。

V1生成器的revision为配置与资源条目按路径排序后，逐项累加UTF-8路径及原始文件字节的SHA256前16位，前缀1-；不含manifest自身。以实际生成器为准。当前限制压缩128MiB、解压256MiB、2048文件；通过限制不等于性能合格。

校验CRC、路径安全、声明资源及大小、JSON有效性、revision及包内外一致性。ZIP输出到assets/packages，catalog在包外。远端modelConfigUrl指HTTPS单模型ZIP，上传使用含revision的新URL；本地目录入口才需要Dart目录登记。封面/权益/业务分类/动作列表不塞进ZIP。发布后台需用户授权。
