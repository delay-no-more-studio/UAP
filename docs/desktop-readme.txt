UAP 0.4.3 · Universal Aerobridge Projector
Open-source jetway replacement for MSFS 2024 · 开源机场廊桥替换工具

We built UAP to give AI-generated airport scenery more realistic boarding bridges.
Choose an existing jetway at a compatible airport and replace it with the included
example or your own rigged Blender model. UAP keeps the existing gate placements.
The same model may serve many stands or more than one airport.

QUICK START

1. Close MSFS. Install the Windows 11 x64 preview or extract the complete portable
   ZIP outside Community. Keep Models beside UAP.exe. Launch UAP.exe.
2. In Settings and advanced tools check Blender and MSFS 2024 SDK Core. Use the
   included example or choose a compatible .blend. Search by ICAO or airport
   name, choose a readable jetway and check which stands use it.
3. Select Replace jetway. Save the installation and backup paths. Restart MSFS
   and check wheel contact, clearance, docking and retraction.

To roll back, close MSFS, move the generated UAP package outside Community and
restore any previous override from the recorded backup. Restart the simulator.

The unsigned installer includes Windows runtimes. The portable app needs WebView2
and Visual C++ x64. The SDK workflow also needs .NET 8 Desktop Runtime.
A streamed or protected package may lack a readable jetway.

FOR SCENERY CREATORS

Custom Blender projects can use their own node names. A working jetway needs
a matching rig and jetway.xml, embedded as a Blender text block or beside the
.blend file. Geometry alone opens as a preview. The generic Blender exporter
currently emits one LOD. Keep existing multi-LOD SimObjects together.

The included UAP-T3.blend is one editable example. Its dedicated adapter uses
six LODs. To use the example directly in Blender, append Collection >
UAP T3 - Bridge and position UAP_Root. Play frames 0–720 at 24 fps. For
automatic conversions, edit the UAP Source scene in a copy.

中文快速使用

UAP 面向所有机场的廊桥替换需求。项目的初衷是让 AI 开发的地景也能拥有更真实的
廊桥。你可以选择本机地景里已有的廊桥型号，换上内置示例或自己制作的兼容模型。
机位沿用机场原有布置。共用该型号的其他机位或机场也可能受到影响。

1. 退出 MSFS 2024，安装 Windows 11 x64 预览版，或将免安装包完整解压到
   Community 以外，保留 UAP.exe 旁的 Models 文件夹。运行 UAP.exe。
2. 在「设置与高级工具」检查 Blender 和 MSFS 2024 SDK Core。选择模型，搜索
   机场或 ICAO，选中可读取的廊桥并核对替换范围。
3. 点击「替换廊桥」，记下安装与备份路径。重启模拟器，检查轮组、净空、靠接及
   收回。恢复时退出模拟器，将新增覆盖包移出 Community，按需放回旧备份。

安装包附带 Windows 运行库。免安装版需 WebView2、Visual C++ x64 运行库，
SDK 流程还需 .NET 8 桌面运行库。程序尚未签名。加密或流式地景可能缺少本地模型。

自制廊桥需要骨架和匹配的 jetway.xml，可内嵌到 Blender 文本块，也可与 .blend
放在同一目录。仅有几何时可预览。通用 Blender 导出目前生成一档 LOD。已有多档
LOD 的模型请保留完整 SimObject。内置 T3 示例走专用路径，保留六档 LOD。
在 Blender 中追加 UAP T3 - Bridge 集合，通过 UAP_Root 整体定位。
如需修改示例的自动转换源，请编辑副本中的 UAP Source 场景。

EXAMPLE LIMITS · 示例限制

The example head turns up to ±48°. Its parked pivot in the Shenzhen configuration
moves about 4 m outward. The seal follows animation travel. Contact forces,
hose deployment and ground power are excluded. Live docking, GSX and FPS remain
unverified.
示例桥头限转 ±48°，深圳配置的停放主轴向外约 4 米。遮罩按行程变形，未计算
接触力。暂未开放空调软管放卷和地面电源功能。实际靠接、GSX 及游戏帧率待验证。

Source, model integration and pull requests · 源码、模型接入与协作
https://github.com/delay-no-more-studio/UAP
https://github.com/delay-no-more-studio/UAP/blob/main/docs/jetways.md
