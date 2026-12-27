# Contributing to UAP · 参与开发

Help us give AI-generated and hand-built airports more realistic jetways. We welcome new bridge designs, support for more airport packages, and reports from pilots testing different aircraft at the gate. Start with [your own model](docs/jetways.md) or the [included example](docs/blender.md).

Fork [UAP](https://github.com/delay-no-more-studio/UAP/fork), branch from `main`, push the change to your fork and [compare branches](https://github.com/delay-no-more-studio/UAP/compare) to open a pull request. Select your fork as the head repository and `delay-no-more-studio/UAP:main` as the base. Draft PRs are welcome. Submissions may be in Chinese or English.

## Choose the checks that match your change

- **Reports** · Share the ICAO, stand, scenery version, aircraft and door, the steps you took, and expected versus observed behaviour. Include a cropped screenshot or a short redacted log. Never attach third-party scenery, credentials or personal paths.
- **Code** · Use Node 22.12+, pnpm 11.19.0 and Rust stable MSVC. The Windows workflow runs on pull requests with read-only repository permissions. See the [Windows setup](docs/windows.md).
- **Models** · Describe source and redistribution rights. Supply matching before and after views. Check doors, contact point, 3 IK chains, 6 canopy tracks, weights, packed textures and LOD thresholds. Document any geometry and texture cost. For the supplied example, edit the `UAP Source` scene in a copy. For an original design, document the matching `jetway.xml`, the rig, and how you verified the exported model.
- **Simulator** · Record parked, docking, connected and retracted poses. If testing performance, state graphics settings, weather, camera, traffic, hardware and frame times. Identify what you could not test.

```powershell
pnpm install --frozen-lockfile
pnpm test
pnpm build
cargo test --manifest-path src-tauri/Cargo.toml --no-default-features --locked
```

Blender 5.2.2 LTS can test the bundled example without an airport or SDK. Run this from the repository root with Blender on PATH.

```powershell
blender -b --factory-startup --disable-autoexec assets/blender/UAP-T3.blend --python-exit-code 1 --python tools/verify_t3.py
```

The check runs in memory. Expect 121 motion samples and an independent append with 320 objects and 62 images in this version. For the gallery, change the script to `tools/render_gallery.py` and append `-- release/gallery`.

## 中文

欢迎为 AI 开发或手工制作的机场贡献新廊桥、转换适配及机位实测记录。提交新设计时请附上骨架、廊桥定义和导出验证方法。

从 main 创建自己的分支，改好后推到自己的 Fork，选择「Compare across forks」，向本仓库 main 提交 PR。说明改动、复现步骤和测试结果。模型改动请附同视角前后图和素材来源。机场问题请写清机场、机位、地景版本、机型和舱门。请勿上传第三方地景、账号信息或带个人路径的日志。

Contributions are accepted under the [project license](LICENSE). Only submit material you can share on those terms.
