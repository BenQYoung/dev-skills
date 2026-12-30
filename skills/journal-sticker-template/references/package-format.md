# 81003 打包约定

用已验证的项目素材包作为格式基准。为新主题使用独立模板 ID，避免覆盖既有主题。修改已发模板时保留其 ID 并递增版本。

ZIP 内用模板 ID 作顶层目录。包含 `document.json`、`cover.webp`、`resources/background.webp`、每件物品的 `resources/material_N.png` 与 `resources/outline_N.png`。底图和完成态封面用高清尺寸 1023 × 1494，贴画和轮廓按各自逻辑边界的 3× 导出。Figma 的图像填充优先使用 PNG，包内沿用 WebP 底图和封面。

沿用 schema_version 1 的字段和类型：

- 顶层含 `schema_version`、`source_id`、`source_version`、`title`、`placement_mode: TARGET`、`tray_order`、`materials`、`content`。
- `content` 含 `width`、`height`、`localFilePath` 和 `views`。逻辑尺寸默认为 341 × 498，路径指向底图，`views` 默认空数组。
- 每件含 `id`、`material_id`、`center_x`、`center_y`、`width`、`height`、`angle`、`level`、`alpha`、`flip`、`localFilePath`、`fileName`、`name` 和 `outline_image`。中心、尺寸和旋转从确认后的完成排版取得，使用逻辑坐标。确保素材层级、素材栏顺序、路径和 ID 对应。

用同一底图和坐标合成完成态封面与待贴效果。逐项核对 ZIP 完整性、相对路径、ID 唯一性、尺寸、PNG 透明通道、贴画与轮廓边界以及视觉落点。App 导入效果只能在实际验证后报告为通过。
