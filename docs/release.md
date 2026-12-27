**UAP · Open-source jetway replacement for Microsoft Flight Simulator 2024**

We built Universal Aerobridge Projector to give **AI-generated airport scenery more realistic boarding bridges**. Choose a jetway already used at your airport, then replace it with a compatible Blender model while keeping the gate placements. The same workflow is available for hand-built scenery.

[Windows installer](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP_0.4.3_x64-setup.exe) · [Portable ZIP](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-0.4.3-Portable.zip) · [Bring your own jetway](https://github.com/delay-no-more-studio/UAP/blob/main/docs/jetways.md) · [Source and PRs](https://github.com/delay-no-more-studio/UAP)

### Replace a jetway

1. Close MSFS. Install the Windows 11 x64 preview or extract the entire portable ZIP outside Community. In **Settings and advanced tools**, check Blender and MSFS 2024 SDK Core.
2. Try the supplied example or select your own rigged Blender model. Search by ICAO or airport name. Check all stands and airports that share the selected jetway model.
3. Click **Replace jetway**. Record the installation and backup paths. Restart MSFS and verify clearance, wheel contact, docking and retraction. To undo, close MSFS, move the generated package out of Community and put any previous override back.

A working replacement requires a locally readable target and a compatible rig. A custom Blender model without a matching `jetway.xml` opens as a preview. The generic Blender exporter currently emits one LOD. The included example uses a dedicated six-LOD adapter. Streamed or protected scenery may not expose the required files.

Windows builds are unsigned. The installer includes the Windows runtimes. The portable workflow needs WebView2, Visual C++ x64 and the .NET 8 Desktop Runtime for SDK setup. Use `SHA256SUMS.txt` to verify the original downloads.

### 中文使用说明

UAP 是面向所有机场的开源廊桥替换工具。它的初衷是让 AI 开发的机场地景也能拥有更真实的廊桥。你可以保留原有机位布局，选择本机可读取的廊桥型号，换上内置示例或自己制作的兼容模型。

关闭模拟器，安装 UAP 或完整解压免安装包。在「设置与高级工具」检查 Blender 和 MSFS 2024 SDK Core。选择模型，搜索机场，核对共用该型号的机位和机场，点击「替换廊桥」。记下安装和备份路径，重启模拟器后检查净空、靠接与收回。自制模型需要匹配的骨架与 `jetway.xml`。欢迎[提交机场适配记录](https://github.com/delay-no-more-studio/UAP/issues/new/choose)或[向 main 提交 PR](https://github.com/delay-no-more-studio/UAP/compare)。

### Example model and test coverage · 示例与验证范围

[Editable example](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-T3.blend) · [Blender guide](https://github.com/delay-no-more-studio/UAP/blob/main/docs/blender.md) · [Before and after](https://github.com/delay-no-more-studio/UAP#before-and-after)

The J19 to Guangzhou T3 comparison illustrates one design. Conversion was checked at Shenzhen (ZGSZ) and with three Xiamen (ZSAM) variants. The example head turns up to ±48°. In the Shenzhen configuration the parked pivot sits about 4 m farther out. The canopy follows animation travel. Live docking, GSX and frame rates remain unverified. Hose deployment and ground power are excluded.

J19 和广州白云 T3 用于展示一种模型改造方案。已验证深圳和厦门示例的转换。内置示例保留六档 LOD，通用 Blender 导出目前生成一档。深圳配置的停放主轴向外约 4 米，桥头限转 ±48°。遮罩按行程形变。实际靠接、GSX 与帧率待实机验证。暂不包含空调软管放卷与地面电源功能。
