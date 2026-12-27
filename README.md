# UAP · Universal Aerobridge Projector

**Open-source jetway replacement for Microsoft Flight Simulator 2024**

We built UAP to give **AI-generated airport scenery more realistic boarding bridges**. An airport can have a detailed terminal yet use the same generic jetway at every gate. UAP lets scenery creators and sim pilots replace that model while keeping the airport’s existing gate placements.

**UAP 是面向所有机场的开源廊桥替换工具。** 我们发起这个项目，是想让 AI 开发的机场地景也能拥有更真实的廊桥。无论地景由 AI 辅助制作还是手工建模，创作者都可以从现有机位出发，选用合适的廊桥，检查它如何伸缩、转向和贴合舱门。

[Download UAP](https://github.com/delay-no-more-studio/UAP/releases) · [中文使用说明](#中文使用说明) · [Bring your own bridge](docs/jetways.md) · [Contribute](CONTRIBUTING.md)

## How replacement works

Choose two things independently.

| | What you choose | What UAP does |
| --- | --- | --- |
| **Airport jetway** | An existing jetway your local scenery exposes | Reads the model and its identity. The replacement uses the same SimObject title, so the scenery keeps its gate placements. |
| **Replacement model** | The included example or your own compatible Blender project | Converts the source, checks its MSFS definitions and builds a separate Community package with the SDK. A model without a matching jetway definition can be previewed. |

**Check the scope before installing.** If gates A1 through A6 all reference one jetway model, choosing that model can change all six. Another airport using the same title can also be affected. A gate with a different model needs a separate replacement. UAP does not create missing gates.

## First replacement

1. Close MSFS. Install the [Windows 11 x64 preview](https://github.com/delay-no-more-studio/UAP/releases/tag/v0.4.3) or extract the whole portable ZIP outside Community. Open UAP and check Blender and MSFS 2024 SDK Core in **Settings and advanced tools**.
2. Start with the included model or select a [compatible Blender project](docs/jetways.md). Search by airport name or ICAO, select the jetway and check which stands share it.
3. Choose **Replace jetway**. Save the installation and backup paths shown in the result. Restart MSFS and check wheel contact, clearance, docking and retraction at each affected stand.

**To restore the original**, exit MSFS and move the generated override out of Community. If UAP backed up a previous override for that target, put it back in its original location. Restart MSFS. The export undo button only handles exported projects.

The Windows builds are unsigned. The installer includes the Windows runtimes. The portable build needs WebView2, Visual C++ x64 and the .NET 8 Desktop Runtime for the SDK workflow. [Windows setup and builds](docs/windows.md)

## Compatibility

The goal is to support jetways across all airports and scenery workflows. What works today depends on the files available locally, the jetway rig and the clearance at the stand.

- **Airport data** · A streamed, encrypted or incomplete package can reference a jetway without exposing a readable model. UAP needs the underlying SimObject.
- **Custom models** · Supply a rig and matching `jetway.xml` for an operational replacement. The generic Blender exporter currently writes one LOD. The six-level setup described below belongs to the included example. [Model requirements](docs/jetways.md)
- **Tests so far** · Conversion and project generation were checked at Shenzhen (ZGSZ) and with three Xiamen (ZSAM) variants. A Shenzhen package compiled with SDK 1.8.1. Live docking, GSX compatibility and frame rates still need in-simulator testing.

## Before and after

**One example from the project.** J19 is the starting mesh in this comparison. The replacement is a three-section glass bridge inspired by Guangzhou Baiyun T3. You can use this example at other compatible airports or start with a different bridge design.

![Example replacement with glass tunnels, wheel carriage, service stairs and canopy](docs/images/00-overview.jpg)

| Original J19 model | Example replacement with the canopy stowed |
| --- | --- |
| ![Original header and front bumper](docs/images/01-source.jpg) | ![Revised doorway, non-slip sill and folded seal](docs/images/02-t3.jpg) |

![Example replacement with sliding doors open and the canopy extended](docs/images/03-boarding.jpg)

These are Blender renders. The close-ups use matching cameras relative to the doorway. The last view shows the boarding pose at frame 360.

- Three inverse kinematics chains control the bridge, head and wheels. Six animation tracks drive the canopy. Seal compression follows travel up to 12 mm. The animation approximates contact without calculating forces.
- Six LOD thresholds stay at **100, 40, 10, 5, 1, 0**. Texture maps replace fine grille wires, saving 37,184 triangles on that component at LOD0.
- Head rotation is limited to ±48°. The parked pivot in the Shenzhen example sits about 4 m farther out. Check adjacent stands. Hose deployment and ground power are excluded.

[Example Blender file](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-T3.blend) · [Append the example to a scene](docs/blender.md) · [Measurements and limits](docs/t3-specifications.md)

## 中文使用说明

**先选廊桥模型，再选要替换的机场廊桥。** 例如，你用 AI 做了一座机场，航站楼已经完成，A1 到 A6 还在共用同一款默认廊桥。只要本机能读取这款廊桥，UAP 就可以沿用原机位布置，单独生成覆盖包。六个机位可能一起变化，其他机场共用同一型号时也可能受影响。

1. 退出模拟器，安装 [Windows 预览版](https://github.com/delay-no-more-studio/UAP/releases/tag/v0.4.3)，或将免安装包完整解压到 Community 以外。打开「设置与高级工具」，检查 Blender 和 MSFS 2024 SDK Core。
2. 可以直接用内置示例，也可以[导入自己的廊桥模型](docs/jetways.md)。按机场名称或 ICAO 搜索，选择廊桥并核对影响范围。
3. 点击「替换廊桥」，记下结果页的安装和备份路径。重启模拟器，逐个检查轮组、净空、靠接和收回。恢复时先退出模拟器，将新增覆盖包移出 Community，按需放回旧备份。

**适配范围**　UAP 面向各种机场和廊桥。流式加载、加密或缺少本地文件的地景可能无法替换。自制模型需要匹配的骨架和 `jetway.xml` 才能作为活动廊桥使用。普通模型可先预览。通用 Blender 导出路径目前生成一档 LOD，内置示例保留六档。

**示例与实测**　上图用 J19 原始网格和参考广州白云 T3 制作的玻璃廊桥展示改造效果，均为 Blender 渲染。已验证深圳 ZGSZ 和厦门 ZSAM 三种型号的转换及工程生成，深圳样例通过 SDK 编译。游戏内靠接、GSX 兼容性与帧率仍待验证。示例遮罩按行程形变，未计算接触力。暂未开放空调软管放卷和地面电源功能。

## Join development

Help another airport get a better bridge. Share an [airport compatibility report](https://github.com/delay-no-more-studio/UAP/issues/new/choose), contribute an original model or improve an importer. Include the airport, stand, scenery version, aircraft, door and what you tested. Keep third-party scenery files out of submissions.

[**Fork UAP**](https://github.com/delay-no-more-studio/UAP/fork) → create a branch → [**open a pull request**](https://github.com/delay-no-more-studio/UAP/compare) against `main`. 欢迎提交新廊桥、机场适配、实测记录和翻译。中英文均可，详见[贡献指南](CONTRIBUTING.md)。

UAP’s original code, documentation and models are released under [Apache-2.0](LICENSE). Third-party components, runtimes and trademarks retain their own terms. Airport scenery and the Microsoft SDK are distributed separately.
