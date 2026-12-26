UAP 0.4.3 · Guangzhou Baiyun T3 · 广州白云 T3 廊桥

Extract the complete portable ZIP and launch UAP.exe. Keep the Models folder beside it.
The portable edition requires WebView2 and the Visual C++ x64 runtime.
Check Blender, .NET 8 Desktop and MSFS 2024 SDK Core in Settings and advanced tools.
Select an airport and jetway, check the affected stands, choose Replace jetway and restart the simulator.
Check clearances at each stand. Head rotation is limited to ±48°. The ZGSZ example moves the parked pivot about 4 m outward.
For source code, contributions and support visit https://github.com/delay-no-more-studio/UAP

免安装版请完整解压后运行 UAP.exe，保留旁边的 Models 文件夹。需已有 WebView2 和 Visual C++ x64 运行库。
Windows 11 x64 · MSFS 2024 预览版

应用版本 0.4.3，内置公开版模型 0.4.3。

普通用户
1. 下载 UAP_0.4.3_x64-setup.exe 并安装。程序会自动选中内置的 Models\UAP-T3.blend。
2. 在“设置与高级工具”检查 Blender 和 MSFS 2024 SDK Core。已用 Blender 5.2.2 LTS 和 SDK 1.8.1 验证导出。Windows 安装包附带 WebView2、.NET 8 桌面运行库和 Visual C++ 运行库。安装程序与应用尚未代码签名。
3. 搜索机场，选择廊桥型号。确认同型号机位的替换范围，点击“替换廊桥”。Steam 如提示确认本次 SDK 编译，请选择继续。
4. 重启 MSFS 2024，检查机位净空、轮组、靠接和收回。结果栏可打开安装、备份和日志目录。
5. 单独运行 UAP.exe 时可手动选择 UAP-T3.blend。请将自改文件另存到安装目录以外。

模型开发者
在 Blender 中选择“文件 → 追加”，进入 UAP-T3.blend 的 Collection，选择 UAP T3 - Bridge。通过 UAP_Root 整体定位，单位为米，+X 指向飞机，+Z 向上。贴图已内嵌。
默认场景在 24 fps 下播放第 0–720 帧。第 216 帧检查展开，第 360 帧检查开门，第 720 帧复位。若需修改 UAP 自动转换的基础几何，请保留 UAP Source 场景名并编辑此场景。详见仓库 docs/blender.md 和 docs/t3-specifications.md。

验证和限制
已完成深圳 ZGSZ 和厦门 ZSAM 三种廊桥的转换及工程生成，深圳样例已通过 MSFS 2024 Package Tool 编译。未实飞验证 GSX、帧率或各机模碰撞。
长行程配置按 22.7–45.7 米的参考型号标定。深圳测试模型停放时主轴比原地景向外约 4 米，桥头转角限制为左右各 48°。请检查邻近机位和所需行程。
罩体使用六条原生动画，褶皱和软垫随行程变形。最终贴合取决于机模舱门数据。未接入空调软管放卷、地面供电或对应控制，保留原有收纳状态的设备外观。六档 LOD 阈值维持 100、40、10、5、1、0。
