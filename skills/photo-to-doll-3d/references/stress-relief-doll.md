# StressReliefDoll 接入

仅当用户要求工程接入或前端 ZIP 时使用。先定位用户当前工程，读取 AGENTS.md、SESSION_SNAPSHOT.md、实时 Git 状态及目标源码；下列路径为定位线索，不能替代当前契约。保留原模型与用户改动，不修改受保护子模块。

## 定位真实契约

- `tools/doll_3d_demo/assets/web/model/model_loader.js`：样例、材质与模型加载能力。
- `tools/doll_3d_demo/assets/web/models/`：GLB 与来源说明。
- `lib/features/doll_3d/models/doll_3d_catalog.dart`：本地目录和分类；同时查资源声明、白名单及缓存标识。
- `tools/doll_3d_demo/assets/web/interaction/material_response.js`：材质交互；视觉 PBR 不自动赋予物理效果。
- `tools/doll_3d_demo/assets/web/presentation/puffer_inflation.js`：河豚形态响应，使用前检查是否存在及当前调用方式。
- `tools/doll_3d_demo/model_packages/README.md` 与 `scripts/package_models.mjs`：运行包协议及打包器。

当前河豚路径使用 `Inflated` morph target 和 `model.inflation` 配置；只有加载器读取目标、转换相同坐标系并由舞台驱动才生效。普通 GLB 带骨骼或动画不意味着所有模型都能自动播放；检查实际分支。不能给旧运行器写未支持的 JSON 字段后宣称功能完成。

## 打包与验证

若安装了 `reference-to-doll-3d`，读取其 `references/frontend-package.md` 的协议细节即可，不循环调用其图片生成路径。否则直接依当前项目打包器和协议制作。

运行 ZIP 根目录包含 manifest/config/resources，不能额外套外层目录或携带任意执行代码。使用当前打包脚本生成文件清单、大小与 revision，不手工伪造哈希。脚本可能重打整个目录，运行前检查影响范围。可编辑来源与参考图单独交付，不混入移动端运行资源。

验证 ZIP 完整性和相对路径、加载与资源释放、旋转、按住/松手、复位、切换和前后台恢复；以实际运行截图对照参考。复用既有动作、音效与权益规则，不为接模型改业务扣次。Android 或 iOS 只有实际验证过才能报告通过；性能结论使用真机 Profile。后端分类、封面、权益和动作接口仍按业务契约接入，不把运行 ZIP 误当成后台配置。
