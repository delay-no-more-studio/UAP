**Windows 11 x64 · Microsoft Flight Simulator 2024 · Open-source preview**

[Windows installer](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP_0.4.3_x64-setup.exe) · [Portable ZIP](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-0.4.3-Portable.zip) · [Editable T3 bridge](https://github.com/delay-no-more-studio/UAP/releases/download/v0.4.3/UAP-T3.blend) · [Source and pull requests](https://github.com/delay-no-more-studio/UAP)

1. Install UAP or extract the entire portable ZIP. Check Blender and the MSFS 2024 SDK Core in **Settings and advanced tools**.
2. Keep the included T3 bridge, search for your airport and choose a readable jetway. Check which stands share the model.
3. Click **Replace jetway**, restart MSFS and verify clearance, docking and retraction. The result screen links to the installed package, backups and logs.

For Blender, append **Collection → UAP T3 - Bridge** and position `UAP_Root`. Play frames 0–720 at 24 fps. [Integration guide](https://github.com/delay-no-more-studio/UAP/blob/main/docs/blender.md) · [Measurements and limitations](https://github.com/delay-no-more-studio/UAP/blob/main/docs/t3-specifications.md)

Windows binaries are unsigned. The portable version needs WebView2 and the VC++ x64 runtime. Use SHA256SUMS.txt to verify downloads. The head rotates up to ±48°. The parked pivot in the Shenzhen example sits about 4 m farther out. Check each stand in the simulator. GSX docking and frame rates have not been tested. Ground power and hose deployment controls are excluded.

**中文快速开始**

安装 UAP 或完整解压免安装包。在「设置与高级工具」确认 Blender 与 MSFS 2024 SDK Core，保留内置 T3 模型。搜索机场，选廊桥，核对同型号机位的影响范围，点击「替换廊桥」。重启模拟器，检查净空、靠接和收回。欢迎通过 [Issues](https://github.com/delay-no-more-studio/UAP/issues) 反馈或向 main 提交 [PR](https://github.com/delay-no-more-studio/UAP/compare)。
