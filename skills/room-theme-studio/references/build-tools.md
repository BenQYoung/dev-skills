# 构建工具

需要 Python 3.10+、支持 WebP 的 Pillow、Node.js（node 命令可用）。生成图片还需要宿主提供的生图能力；本包不含模型、API 密钥或额度。新主题与视觉设计默认需要 huashu-design，缺失时主动引导安装（见 huashu-install.md）；journal-sticker-template 是可选参考，均不随包转发。

以下命令从 skill 根目录执行，路径替换为自己的工程路径：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install Pillow
.venv/bin/python scripts/optimize_assets.py /path/to/source/scene.json /path/to/optimized
.venv/bin/python scripts/check_spatial.py /path/to/optimized/scene.json --output /path/to/optimized/geometry-report.json
.venv/bin/python assets/editor-template/build_package.py /path/to/optimized
.venv/bin/python scripts/validate_mobile_zip.py /path/to/optimized/手机资源包.zip
```

Windows 使用 `.venv/Scripts/python.exe`。构建输入为符合 data-contract.md 的 scene.json 与其引用的 assets 图片；输出目录需要可写，构建会更新该目录的场景、资源包与编辑器，首次制作使用新目录。模板包含离线 JSZip 及其 LICENSE.markdown。构建成功之后仍需进行视觉检查与编辑导出再导入验收。

基础模板没有接入空间状态机。上述命令只完成压缩、离线几何校验和打包，不能证明拖动交集标红、松手回退或导出拦截已实现。交付新编辑器前按 spatial-rules.md 接入并完成浏览器验收。check_spatial.py 仅校验严格创作规则，不是参考 Android 兼容校验器。

新版UI手册的美术交接包、素材占地表、初始摆位表、主页背景/货架缩略图与首屏遮挡预览不由现有构建脚本自动生成，须按 ui-material-production.md 补齐。脚本的可配置画布检查不等于已验证3750×1624、Y=640的新出图基线。
