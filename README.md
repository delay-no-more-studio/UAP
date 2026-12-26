# UAP · Universal Aerobridge Projector

Give a gate in **Microsoft Flight Simulator 2024** a three-section glass boarding bridge inspired by Guangzhou Baiyun T3. UAP reads the jetway you select, adapts the rig to its control points and builds an override package for your simulator. Scenery developers can use the editable Blender bridge independently.

**[Download for Windows](https://github.com/delay-no-more-studio/UAP/releases)** · [Get the Blender file](https://github.com/delay-no-more-studio/UAP/raw/refs/heads/main/assets/blender/UAP-T3.blend) · [Contribute](CONTRIBUTING.md) · [中文使用说明](#中文使用说明)

![The T3 glass boarding bridge, wheel carriage, stairs and canopy rendered in Blender](docs/images/00-overview.jpg)

## Your first gate

1. Install the Windows 11 x64 preview or extract the whole portable ZIP. Open **Settings and advanced tools** and check Blender and MSFS 2024 SDK Core. The installer includes the Windows runtimes. Builds are unsigned.
2. Keep **UAP-T3.blend** selected. Search for the airport by ICAO, choose the jetway and check which stands share it. A replacement can affect every stand that uses the same model.
3. Click **Replace jetway**. UAP converts, compiles and installs the override. Restart MSFS and check clearance, wheel contact, docking and retraction.

**To roll back**, note the installation and backup locations in the result screen. Close MSFS and move only the generated UAP package outside Community. If you previously had a UAP override for that target, restore its backup to the original folder. The export undo button does not restore installed scenery.

## Before and after

| Before · J19 source | After · T3 at rest |
| --- | --- |
| ![Original bridge head and threshold](docs/images/01-source.jpg) | ![Revised doorway, folded canopy and non-slip plate](docs/images/02-t3.jpg) |

![T3 with the canopy extended and the doors open](docs/images/03-boarding.jpg)

These Blender renders use matching cameras relative to the doorway. Compare the original header and front bumper with the revised door clearance, sill and folded seal. The third view shows the boarding pose at frame 360. No aircraft or simulator capture is used.

## What moves

- Three IK chains drive the bridge, cab and wheels. Six tracks let the sides of the canopy extend and bend independently and move its top in two directions. Seal compression follows travel, up to 12 mm. This is a kinematic approximation.
- All six LOD thresholds stay at **100, 40, 10, 5, 1, 0**. Shared alpha and normal maps replace inner grille wires, saving 37,184 triangles on that component at LOD0. In-sim FPS has not been measured.
- Hose deployment and ground power are excluded. Stowed equipment remains visible.

**Compatibility preview.** The converter was tested with ZGSZ and three ZSAM variants. A ZGSZ override compiled with SDK 1.8.1. The parked pivot in that example moves about 4 m outward. Head rotation is limited to ±48°. Verify stand clearance with each aircraft. Live GSX docking is unverified. Streamed, encrypted or inaccessible scenery may not expose a usable target.

## Use the bridge in Blender

Open `assets/blender/UAP-T3.blend` with Blender 5.2.2 LTS. Play frames 0–720 at 24 fps to see the doors and seal move. In a separate project choose **File → Append → UAP-T3.blend → Collection → UAP T3 - Bridge**. Position `UAP_Root` at the pillar base. One unit is one metre, +X faces the aircraft and +Z points up. Textures are packed. To change the conversion source, edit **UAP Source** in a copy.

[Blender integration](docs/blender.md) · [Measured dimensions and references](docs/t3-specifications.md) · [Windows build](docs/windows.md) · [Report a problem](https://github.com/delay-no-more-studio/UAP/issues/new/choose)

## 中文使用说明

1. 安装 Windows 预览版或完整解压免安装包，打开「设置与高级工具」，检查 Blender 和 MSFS 2024 SDK Core。
2. 保留内置 T3 模型，搜索机场，选中廊桥。确认同型号机位的影响范围。
3. 点击「替换廊桥」，完成后重启模拟器，检查净空、轮组、对接和收回。需要恢复时，退出模拟器，将结果栏标明的 UAP 覆盖包移出 Community。如原本已有该目标的 UAP 包，从备份恢复。

对比图为同视角 Blender 渲染。左图是原始 J19，右图是改造后收起的遮罩，下图是展开效果。深圳测试机位的停放主轴向外约 4 米，桥头限转 ±48°。未验证实机游戏帧率与 GSX 靠接。暂不包含空调软管放卷和地面供电功能。

## Join development

**[Fork](https://github.com/delay-no-more-studio/UAP/fork) → create a branch → [open a pull request](https://github.com/delay-no-more-studio/UAP/compare) against `main`.** Airport reports, fixes, translations and model improvements are welcome in English or Chinese. Follow the [contribution guide](CONTRIBUTING.md). 欢迎提交机场适配、模型改进和中英文 PR。

The original UAP code, documentation and bridge artwork are released under [Apache-2.0](LICENSE). Third-party components, runtimes and trademarks remain subject to their own terms. No third-party airport packages or Microsoft SDK are included.
