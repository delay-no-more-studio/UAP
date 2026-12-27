# UAP 模型示例 · 将 T3 廊桥接入你的地景

UAP 的目标是让 AI 开发的地景拥有更真实的廊桥，也支持手工制作的机场。这里用一座三节玻璃廊桥演示如何复用建模、骨架和动画。想让其他型号适配自己的机场，可先看[自制廊桥接入指南](jetways.md)。

[下载 UAP-T3.blend](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-T3.blend) 或直接打开仓库内的 `assets/blender/UAP-T3.blend`。公开版保留模型几何、动画和转换源场景，清理了原工程路径。基于 Blender 5.2.2 LTS 制作，贴图已经打包。首次打开时可关闭自动运行脚本。

![长行程廊桥在停放位置的侧视图](images/t3-bridge.png)

## 在其他 Blender 工程中使用

1. 在目标工程选择 **文件 → 追加 → UAP-T3.blend → Collection → UAP T3 - Bridge**。若要从原文件同步更新，选择链接并按需使用库覆盖。已在空白工程验证追加。
2. 场景采用米制，1 单位代表 1 米。将 `UAP_Root` 放到固定立柱底部，沿 Z 轴旋转。局部 +X 指向飞机，+Z 向上。保留对象父子关系、骨骼和修改器。避免在单节通道或轮组上单独应用缩放。
3. 以 24 fps 查看第 0–720 帧。第 0 帧为收起，第 216 帧为罩体贴合示意，第 360 帧防护门开启，第 480 帧关门，第 720 帧复位。时间轴只示范桥头动作。
4. 如需自行驱动，先清除 `UAP_HoodRig`、`UAP_BoardingDoor_Inner`、`UAP_BoardingDoor_Outer` 上以 `Review - ` 开头的活动动作。原生 NLA 轨道保持静音，可逐条使用。顶部两轨中点为中立位置，部署和弯折从 0 开始。轮组转向中点为直行。

| 用途 | 节点或轨道 | 接入方式 |
| --- | --- | --- |
| 主桥 | `UAP_MainRotation` → `UAP_MainEnd` | 主 IK 链。伸缩节沿各自局部 X 轴滑动 |
| 桥头 | `UAP_SecondaryStart` → `UAP_Contact` | 副 IK 链。接触点处于地板高度的缓冲器前缘 |
| 轮组 | `IK_Wheels_Ctrl_01` → `IK_Wheels_Ctrl_03` | 贴地链。转向用 `UAP_BogieSteer`，轮轴用 `UAP_WheelPivot_A/B` |
| 遮罩 | `UAP_HoodRig` | 左右各有 Deployment、Bend，另有 Top_Horizontal、Top_Vertical |
| 防护门 | `UAP_BoardingDoor` | 两条轨道共同开闭，两扇门行程分别为 0.80 m、1.36 m |

## 在 UAP 和 MSFS 中使用

- UAP 自动转换读取 **UAP Source** 场景，按目标机场的原始控制点重新生成桥体。请另存副本，再改该场景的原始几何，保留名称。预览集合的手动调整只影响 Blender 接入。需要在每次导出时保留的桥头改动，见 `src-tauri/resources/jetway_t3.py` 和 `jetway_canopy.py`。
- 完成一次转换后，取任务目录中的 `prepared/SimObject` 作为机场集成起点。保留 `sim.cfg`、`model` 和 `texture` 的相对目录。模型 XML 包含三条 IK 链、各节点限制、六个罩体行为、轮组和门控。直接从播放场景导出通用 glTF 不包含这些 MSFS 配置。
- 继续编辑已适配模型时，保留 `prepared/universal_aerobridge_uap.blend` 旁的 `SimObject` 和 `conversion-report.json`。使用此示例更换目标机场时，请重新选择独立的 `UAP-T3.blend`。请为重复使用的机位检查停放净空及机模舱门定义。

![桥头遮罩展开和踏板近景](images/t3-canopy.png)

## 靠接与性能

按 [MSFS 2024 廊桥规范](https://docs.flightsimulator.com/msfs2024/retail/models-and-textures/modeling/landscape/jetways/)分别控制左右下铰轴、肩部弯折与顶部前后、上下调整。机构设计参考 [HÜBNER 折叠罩](https://www.hubner-group.com/en/products/folding-canopies/folding-canopies-for-passenger-boarding-bridges/)。十道褶随行程展开，软垫前部按关节行程最多压缩 12 mm。模型使用运动学近似，未计算接触压力或实时检测机身碰撞。具体贴合取决于飞机的舱门数据。

桥底双风扇护网保留外圈、辐条、叶片及螺钉。内侧 28 圈细丝改用共享的 256 × 16 透明度和法线贴图。相对同一部件改造前，LOD0、1、2、3 分别少 37,184、11,648、2,136、1,490 个三角形。LOD4、5 沿用原远景轮廓。六档 MinSize 仍是 100、40、10、5、1、0。以上为几何统计，未测游戏帧率。

查看[实物规格、测量方法和限制](t3-specifications.md)及[构建与验证流程](windows.md)。
