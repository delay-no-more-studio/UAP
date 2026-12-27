# Bring your own jetway · 接入自制廊桥

UAP helps creators give AI-generated airports more realistic jetways. A detailed terminal may still use a generic bridge at every stand. Start with a gate at your airport, then choose a bridge that suits its layout and aircraft.

## First identify the airport model

Find the existing jetway by ICAO or select its local SimObject directory in Settings. UAP needs the target's `sim.cfg`, the referenced model configuration and XML, the geometry and the resources they use. A reference in scenery alone may be insufficient. Review all stands and airports that share the title. UAP builds an override for that model and leaves gate placements in the airport package.

## Choose a source

| Source | What to do | Result |
| --- | --- | --- |
| Included example | Select the bundled `UAP-T3.blend`. Edit the **UAP Source** scene in a copy if needed. | The dedicated adapter reads the target’s control points and rebuilds the bridge. This example has six LODs. |
| Your own rigged Blender model | Make your scene active and the geometry visible. Provide a Blender text block named `jetway.xml` or save a file with that name alongside the `.blend`. | The generic exporter uses your rig and definitions. Validate geometry and fit against the target yourself. This path currently emits one LOD. |
| Geometry without a jetway definition | Select your Blender project to inspect the visible geometry. | UAP returns a preview. Add a rig and aircraft docking definitions before installation. |
| Complete exported SimObject | Open the advanced workspace and select the whole SimObject folder. Keep the relative paths intact. | Inspect the package and its model references before creating an override project. |

The original J19 object names belong to the included example’s adapter. A new bridge design can use its own node names if the XML and exported scene agree. If your design already has several LODs, keep the complete authored SimObject together. Re-exporting a plain Blender scene through the generic exporter will replace its XML LOD list with a single entry.

## Check your own rig

1. Start with an MSFS `ModelInfo` definition. If both forms of `jetway.xml` exist, the embedded text block takes precedence. Ensure declared animation names match the exported animation tracks.
2. Check the three chains `IK_MainHandle`, `IK_SecondaryHandle` and `IK_WheelsGroundLock`. Verify their start and end nodes, speeds and limits against the actual model. Check hood deployment, bend and top motion, plus wheel roll and orientation.
3. Inspect the generated `SimObject` and `conversion-report.json`. A successful export confirms only that the files were created. Compile with the SDK, then inspect the loaded bridge in MSFS at rest, during docking and after retraction.
4. Record the scenery version, aircraft and door. Check wheel and stair clearance, the sill and seal at the door, and adjacent stands sharing the same model. [Share your findings](../CONTRIBUTING.md).

For implementation details see [source selection](../src-tauri/resources/prepare_universal.py), [generic export](../src-tauri/resources/export_blender_scene.py), [asset checks](../src/core/assets.ts) and [installation flow](../src/replaceJetway.ts).

## 从自己的机场开始

UAP 的初衷是让 AI 开发的机场地景也有符合机位布局和机型需求的廊桥。先按机场名称或 ICAO 找到要替换的型号。机场里可能只有廊桥引用，转换还需要本机可读取的 SimObject、模型配置、XML、几何及相关资源。请核对所有共用该型号的机位和机场。

- **先试用**　选择内置模型。它有专用适配脚本，会读取目标控制点，生成六档 LOD。修改示例时请另存副本，编辑 **UAP Source** 场景。参阅[示例模型接入指南](blender.md)。
- **接入独立设计**　在 Blender 中激活目标场景，确保几何可见。在工程内创建名为 `jetway.xml` 的文本块，或将同名文件与 `.blend` 放在同一目录。两者同时存在时优先读取内嵌文本。自制模型可沿用自己的节点名，保证与 XML 对应即可。J19 的对象名只用于内置示例的专用适配。
- **检查能否安装**　只有几何时可先预览。要让廊桥运动，需提供与骨架对应的 MSFS 定义，检查主桥、桥头、轮组三条 IK 链，以及遮罩和轮组动画。通用导出器当前将 XML 的 LOD 列表重写为一档。多档模型请保留完整的已导出 SimObject，使用高级工作区检查原始资产。
- **进游戏验收**　核对转换报告和编译结果，再按机位检查停放、靠接、贴合与收回。留意轮组、服务梯、舱门和邻机位的净空。欢迎带上机场、地景版本、机位、机型、舱门与截图[提交适配记录](../CONTRIBUTING.md)。
