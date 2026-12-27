# UAP · Windows 运行与构建指南

UAP 帮助 AI 辅助制作和手工制作地景的开发者，为机场已有机位替换更真实的廊桥。使用内置示例即可试用。若有自己的设计，请先阅读[自制廊桥接入指南](jetways.md)。

正式目标是 **Windows 11 x64**。在 [GitHub Releases](https://github.com/delay-no-more-studio/UAP/releases) 下载预览版安装程序。

## 获取代码

当前交付分支为 `main`。安装 [Git for Windows](https://git-scm.com/downloads/win)，在 PowerShell 执行：

```powershell
git clone --branch main --single-branch https://github.com/delay-no-more-studio/UAP.git UAP
cd UAP
```

也可以在 GitHub 切换到该分支，选择 Code → Download ZIP，解压后在项目根目录打开 PowerShell。项目根目录应包含 `package.json`。

## 安装开发依赖

1. [Node.js](https://nodejs.org/) 22.12 或更高的受支持版本。
2. [Rust](https://rustup.rs/)，使用默认 MSVC 工具链。
3. [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/)，勾选“使用 C++ 的桌面开发”，包含 MSVC 编译工具和 Windows SDK。
4. [7-Zip](https://www.7-zip.org/) 用于解包核对安装程序内的模型。请让 7z.exe 位于 PATH 或默认安装目录。
5. [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)，Windows 11 通常已有；没有时安装 Evergreen Runtime。

安装完成后重新打开 PowerShell，让 PATH 生效：

```powershell
node --version
cargo --version
npm install -g pnpm@11.19.0
pnpm install --frozen-lockfile
pnpm desktop
```

这会打开 UAP 桌面窗口。开发依赖只用于源码运行与构建；通过安装包运行 UAP 无需另行安装 Node.js、Rust 或 Python。

若只想检查网页界面，可执行 `pnpm dev`，浏览器打开 `http://127.0.0.1:1420/`。网页预览不能验证 Windows 原生目录导出或桌面运行环境。

## 构建 Windows 安装包

已安装上述构建依赖并运行 `pnpm install --frozen-lockfile` 后，也可以在项目根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/package-windows.ps1
```

脚本会运行前端和原生导出测试，再构建桌面程序，将 `UAP.exe`、安装包、使用说明和校验和整理到 `release/UAP-<版本>-windows-x64/`。直接运行版需要电脑已有 WebView2；安装包可补装该运行时。两者均不需要另行启动网页服务。

在 Windows 项目目录执行：

```powershell
rustup target add x86_64-pc-windows-msvc
pnpm desktop:build
```

构建目标固定为 `x86_64-pc-windows-msvc`，主程序名称为 `UAP.exe`。NSIS 安装包目录：

```text
src-tauri\target\x86_64-pc-windows-msvc\release\bundle\nsis\
```

安装包按当前 Windows 用户安装，内置官方 WebView2、.NET 8 Desktop Runtime x64 和 Visual C++ x64 运行库的离线安装器。运行库安装器在构建时从微软下载并校验，系统级安装可能需要管理员权限。项目当前未配置发布签名，构建脚本会在交付目录同时生成 SHA-256 校验清单。

## 验证内置廊桥示例

可直接对发行文件运行下列检查。请根据实际安装路径调整环境变量，目标机场需由开发者本地提供。仅检查 Blender 追加与动画时可使用 [贡献指南](../CONTRIBUTING.md) 中的独立命令，无需安装机场。

```powershell
$env:UAP_BLENDER = 'D:\Blender\blender.exe'
$env:UAP_MSFS_SDK = 'D:\MSFS 2024 SDK'
$env:UAP_ZGSZ_SIMOBJECT = 'E:\MSFS Community\Community\zgsz-shenzhenbaoan(24)\SimObjects\Airplanes\ZGSZ-JETWAY'
$check = Join-Path 'release' ('t3-' + [guid]::NewGuid().ToString('N'))
pnpm verify:t3 -Portable assets/blender/UAP-T3.blend -Output $check
if ($LASTEXITCODE) { throw 'T3 verification failed' }
$model = 'assets/blender/UAP-T3.blend'
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/package-windows.ps1 -T3Model $model
```

已有独立模型时可用 `pnpm verify:t3 -Portable 'D:\Models\UAP-T3.blend'` 跳过从原始文件生成预览。每次检查使用新目录，测试门轨间隙、罩体形变、复位、空白工程追加、内嵌贴图、LOD、程序内置脚本导入、改名后重新导出和地景覆盖草稿。检查不会启动模拟器、调用 Package Tool 或写入 Community。成功生成草稿后仍需另行进行游戏内验收。

带模型构建会把验证过的文件作为 Tauri 资源安装到 `Models\UAP-T3.blend`，并在交付目录附上同一份独立文件和校验清单。直接运行 `UAP.exe` 时可手动导入独立文件。省略 `-T3Model` 和 `UAP_T3_MODEL` 时，打包脚本默认使用仓库的 `assets/blender/UAP-T3.blend`。安装包必须包含模型。构建脚本用 7-Zip 提取 NSIS 内的模型并核对 SHA-256。安装包包含 Windows 运行库，用户仍需在本机安装 Blender 和 MSFS SDK Core。

## 获取 GitHub CI 产物

仓库的 **Actions → Validate UAP** 会在推送后运行 Windows 检查与构建。日常推送不保存重复安装包。如需临时附件，手动触发 workflow_dispatch，并在存储配额可用时从 Artifacts 下载保留一天的 `UAP-Windows-installer`。

推送与应用版本一致的 `v<版本>` 标签会触发 **Publish Windows installer**，由 Windows 运行器构建并打包。核对 GitHub Release 附件中的 `SHA256SUMS.txt` 可校验安装程序。

如果任务失败，或者还没有 artifact，就表示本次构建没有可用安装包，不能用本地 macOS 构建代替。CI 使用 Windows Server 2022 构建宿主，成功生成 exe 仍需 Windows 11 实机验收。

## 当前功能与限制

- 可按机场和廊桥型号选择本机可读取的目标。共用同一 SimObject 标题的机位都可能受到影响。
- 自制 `.blend` 可预览几何。用作活动廊桥时，需要提供与骨架匹配的 `jetway.xml` 并通过模型校验。通用导出器当前创建一档 LOD。内置示例使用专用适配器并保留六档 LOD。
- 完整 SimObject 目录可进行静态检查，glTF/GLB 可预览。
- 桌面版自动检测 Blender、MSFS Packages、SDK 和 SDK 安装所需的 .NET 8 Desktop Runtime x64。设置里提供 Blender 和 .NET 官方下载。点击“下载并安装微软 SDK Core”后，UAP 读取微软发布目录，下载完整 ZIP，验证 MSI 签名并启动微软安装界面。如果使用不同的游戏版本，可通过游戏开发者模式的 Help → SDK Installer 取得对应的 SDK。
- 一键替换会将经过校验的安装包写入 Community2024 或 Community。同目标旧包移到 `UAP-Backups`。原机场 XML 工作流在高级工作区。
- 桌面撤销仅移除本次会话导出的未修改工程，不会恢复或修改游戏中的地景。

欢迎提交 [测试记录和拉取请求](../CONTRIBUTING.md)。
