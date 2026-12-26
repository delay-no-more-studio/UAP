use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Component, Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

fn err(e: impl std::fmt::Display) -> String {
    e.to_string()
}
// The SDK launcher does not reliably accept Win32 verbatim paths returned by
// canonicalize (or by the export receipt). Keep canonical paths for validation,
// but pass conventional absolute paths to the external tool.
fn sdk_path(path: &Path) -> PathBuf {
    #[cfg(windows)]
    {
        let text = path.to_string_lossy();
        if let Some(rest) = text.strip_prefix(r"\\?\UNC\") {
            return PathBuf::from(format!(r"\\{rest}"));
        }
        if let Some(rest) = text.strip_prefix(r"\\?\") {
            return PathBuf::from(rest);
        }
    }
    path.to_path_buf()
}
fn relative(text: &str) -> Result<PathBuf, String> {
    let path = PathBuf::from(text.replace('\\', "/"));
    if text.is_empty()
        || text.contains(':')
        || path
            .components()
            .any(|p| !matches!(p, Component::Normal(_)))
    {
        return Err("Unsafe package path".into());
    }
    Ok(path)
}
fn files(root: &Path) -> Result<Vec<PathBuf>, String> {
    let mut result = Vec::new();
    let mut pending = vec![root.to_path_buf()];
    while let Some(dir) = pending.pop() {
        for e in fs::read_dir(dir).map_err(err)? {
            let p = e.map_err(err)?.path();
            let m = fs::symlink_metadata(&p).map_err(err)?;
            if m.file_type().is_symlink() {
                return Err("Package links are not supported".into());
            }
            if m.is_dir() {
                pending.push(p)
            } else if m.is_file() {
                result.push(p)
            }
            if result.len() > 10_000 {
                return Err("Package file limit exceeded".into());
            }
        }
    }
    Ok(result)
}
fn read_json(path: &Path) -> Result<Value, String> {
    serde_json::from_slice(&fs::read(path).map_err(err)?).map_err(err)
}

const PACKAGE_TOOL: &str = "Tools/bin/fspackagetool.exe";
const BLENDER_ADDON: &str = "Tools/Blender/addons/io_scene_gltf2_msfs_2024/__init__.py";

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SdkStatus {
    pub root: PathBuf,
    pub version: Option<String>,
    pub is_msfs_2024: bool,
    pub package_tool: bool,
    pub blender_exporter: bool,
}

fn inspect_sdk(root: &Path) -> SdkStatus {
    let root = sdk_path(&root.canonicalize().unwrap_or_else(|_| root.to_path_buf()));
    let blender_exporter = root.join(BLENDER_ADDON).is_file();
    let is_msfs_2024 = blender_exporter || root.join("ModelBehaviorDefs/Asobo_EX1").is_dir();
    let package_tool = is_msfs_2024 && root.join(PACKAGE_TOOL).is_file();
    let version = is_msfs_2024
        .then(|| fs::read_to_string(root.join("version.txt")).ok())
        .flatten()
        .and_then(|text| {
            text.lines()
                .map(str::trim)
                .find(|line| !line.is_empty())
                .map(str::to_owned)
        });
    SdkStatus {
        root,
        version,
        is_msfs_2024,
        package_tool,
        blender_exporter,
    }
}

#[cfg(windows)]
fn windows_sdk_locations() -> Vec<PathBuf> {
    use windows_sys::Win32::{
        Storage::FileSystem::{GetDriveTypeW, GetLogicalDrives},
        System::WindowsProgramming::DRIVE_FIXED,
    };
    use winreg::{enums::*, RegKey};

    let mut paths = Vec::new();
    for (hive, view) in [
        (HKEY_LOCAL_MACHINE, KEY_WOW64_64KEY),
        (HKEY_LOCAL_MACHINE, KEY_WOW64_32KEY),
        (HKEY_CURRENT_USER, KEY_WOW64_64KEY),
    ] {
        let Ok(uninstall) = RegKey::predef(hive).open_subkey_with_flags(
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            KEY_READ | view,
        ) else {
            continue;
        };
        for name in uninstall.enum_keys().flatten() {
            let Ok(entry) = uninstall.open_subkey_with_flags(name, KEY_READ | view) else {
                continue;
            };
            if entry
                .get_value::<String, _>("DisplayName")
                .is_ok_and(|name| name.starts_with("Microsoft Flight Simulator 2024 SDK"))
            {
                if let Ok(location) = entry.get_value::<String, _>("InstallLocation") {
                    if !location.trim().is_empty() {
                        paths.push(PathBuf::from(location.trim()));
                    }
                }
            }
        }
    }
    // The SDK installer defaults to a root folder. Probe fixed drives only.
    let drives = unsafe { GetLogicalDrives() };
    for letter in b'A'..=b'Z' {
        if drives & (1 << (letter - b'A')) != 0 {
            let root = [u16::from(letter), u16::from(b':'), u16::from(b'\\'), 0];
            if unsafe { GetDriveTypeW(root.as_ptr()) } == DRIVE_FIXED {
                paths.push(PathBuf::from(format!(
                    "{}:\\MSFS 2024 SDK",
                    char::from(letter)
                )));
            }
        }
    }
    paths
}

pub fn detect_sdk(preferred: Option<&Path>) -> Option<SdkStatus> {
    if let Some(root) = preferred {
        return Some(inspect_sdk(root));
    }
    let mut candidates: Vec<_> = ["UAP_MSFS_SDK", "MSFS2024_SDK"]
        .iter()
        .filter_map(std::env::var_os)
        .filter(|p| !p.is_empty())
        .map(PathBuf::from)
        .collect();
    #[cfg(windows)]
    candidates.extend(windows_sdk_locations());
    let mut partial = None;
    for root in candidates {
        let status = inspect_sdk(&root);
        if status.package_tool && status.blender_exporter {
            return Some(status);
        }
        if status.is_msfs_2024 && partial.is_none() {
            partial = Some(status);
        }
    }
    partial
}

#[derive(Serialize, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct BuildReceipt {
    pub project: String,
    pub package: String,
    pub log: String,
    pub file_count: usize,
}

pub fn validate_package(root: &Path) -> Result<usize, String> {
    let manifest = read_json(&root.join("manifest.json"))?;
    if manifest["creator"] != "UAP" {
        return Err("Not a UAP package".into());
    }
    let layout = read_json(&root.join("layout.json"))?;
    let content = layout["content"].as_array().ok_or("Invalid layout")?;
    if content.is_empty() {
        return Err("SDK produced an empty package".into());
    }
    let mut has_model = false;
    let mut has_cfg = false;
    for entry in content {
        let p = relative(entry["path"].as_str().ok_or("Invalid layout path")?)?;
        let file = root.join(&p);
        let meta = fs::metadata(&file).map_err(err)?;
        if !meta.is_file() || Some(meta.len()) != entry["size"].as_u64() {
            return Err(format!("Missing or changed compiled file: {}", p.display()));
        }
        has_cfg |= p.file_name().is_some_and(|n| n == "sim.cfg");
        if p.extension()
            .is_some_and(|n| n.eq_ignore_ascii_case("gltf"))
        {
            has_model = true;
            let doc = read_json(&file)?;
            for key in ["images", "buffers"] {
                if let Some(items) = doc[key].as_array() {
                    for item in items {
                        if let Some(uri) = item["uri"].as_str() {
                            if uri.starts_with("data:") {
                                continue;
                            }
                            let resolved = file.parent().unwrap().join(uri.replace('\\', "/"));
                            let resolved = resolved
                                .canonicalize()
                                .map_err(|e| format!("Compiled {key} dependency {uri}: {e}"))?;
                            if !resolved.starts_with(root.canonicalize().map_err(err)?) {
                                return Err("Dependency escapes package".into());
                            }
                        }
                    }
                }
            }
            for mat in doc["materials"].as_array().into_iter().flatten() {
                if mat.get("pbrMetallicRoughness").is_none() {
                    return Err("Compiled model lost PBR materials".into());
                }
            }
        }
    }
    if !has_model || !has_cfg {
        return Err("SDK package has no jetway model or sim.cfg".into());
    }
    Ok(content.len())
}

fn sdk_report_error(build: &Path) -> Result<(), String> {
    for file in files(build)? {
        if !file.file_name().is_some_and(|n| n == "_RPTErrors.xml") {
            continue;
        }
        let report = fs::read_to_string(&file).map_err(err)?;
        if ["<RPTError>", "<RPTError ", "<Error>", "<Error ", "<error>", "<error "]
            .iter()
            .any(|tag| report.contains(tag))
        {
            return Err(format!("SDK reported errors. {}", file.display()));
        }
    }
    Ok(())
}

pub fn compile(project: &Path, sdk: &Path, use_steam: bool) -> Result<BuildReceipt, String> {
    let project = sdk_path(&project.canonicalize().map_err(err)?);
    let name = project
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or("Invalid project name")?;
    if !(name.starts_with("uap-") || name.starts_with("zz-uap-"))
        || !project.join("UAP.xml").is_file()
    {
        return Err("Select a UAP exported project".into());
    }
    let sdk = inspect_sdk(sdk);
    if !sdk.package_tool {
        return Err(format!(
            "MSFS 2024 SDK Package Tool not found in {}",
            sdk.root.display()
        ));
    }
    let exe = sdk.root.join(PACKAGE_TOOL);
    let build = project.join(format!("SDK-Build-{}", uuid::Uuid::new_v4()));
    fs::create_dir(&build).map_err(err)?;
    let log = build.join("compile.log");
    let builder_log = std::env::var_os("APPDATA")
        .map(|p| PathBuf::from(p).join("Microsoft Flight Simulator 2024/BuilderLogError.txt"));
    let builder_offset = builder_log
        .as_ref()
        .and_then(|p| fs::metadata(p).ok())
        .map(|m| m.len() as usize)
        .unwrap_or(0);
    let output = fs::File::create(&log).map_err(err)?;
    fs::write(
        build.join("invocation.json"),
        serde_json::to_vec_pretty(&json!({
            "executable": exe, "project": project.join("UAP.xml"),
            "output": build, "forceSteam": use_steam, "startedAtUnix": std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH).map_err(err)?.as_secs()
        }))
        .map_err(err)?,
    )
    .map_err(err)?;
    let mut command = Command::new(exe);
    command
        .arg(project.join("UAP.xml"))
        .arg("-outputdir")
        .arg(&build)
        .arg("-tempdir")
        .arg(build.join("Temp"))
        .args(["-rebuild", "-nopause"])
        .current_dir(&project)
        .stdin(Stdio::null())
        .stdout(output.try_clone().map_err(err)?)
        .stderr(output);
    if use_steam {
        command.arg("-forcesteam");
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command.spawn().map_err(err)?;
    let start = Instant::now();
    let status = loop {
        if let Some(status) = child.try_wait().map_err(err)? {
            break status;
        }
        if start.elapsed() > Duration::from_secs(1200) {
            let _ = child.kill();
            let _ = child.wait();
            return Err(format!(
                "SDK timeout; Steam may need launch confirmation. Log: {}",
                log.display()
            ));
        }
        thread::sleep(Duration::from_millis(500));
    };
    if !status.success() {
        return Err(format!("SDK failed ({status}). Log: {}", log.display()));
    }
    let mut package = build.join("Packages").join(name);
    sdk_report_error(&build)?;
    // Steam may return from the launcher before its argument confirmation and
    // before FlightSimulator finishes building. Exit code 0 is not completion.
    // Wait for a validated fresh output, allowing Steam confirmation to happen.
    let mut validation_error = None;
    loop {
        // Resolve the location after Steam starts producing output, rather
        // than choosing a nonexistent fallback when its launcher exits early.
        if build.join("Packages").join(name).is_dir() {
            package = build.join("Packages").join(name);
        } else if build.join(name).is_dir() {
            package = build.join(name);
        }
        if let Some(path) = &builder_log {
            if let Ok(bytes) = fs::read(path) {
                let delta = &bytes[if bytes.len() >= builder_offset {
                    builder_offset
                } else {
                    0
                }..];
                let text = String::from_utf8_lossy(delta);
                if text.contains(&format!("Package Validation failed for '{name}'")) {
                    fs::write(build.join("sdk-errors.log"), delta).map_err(err)?;
                    return Err(format!(
                        "SDK package validation failed. Details: {}",
                        build.join("sdk-errors.log").display()
                    ));
                }
            }
        }
        if package.join("layout.json").is_file() {
            match validate_package(&package) {
                Ok(_) => break,
                Err(error) => validation_error = Some(error),
            }
        }
        if start.elapsed() > Duration::from_secs(1200) {
            if let Some(error) = validation_error {
                return Err(format!(
                    "SDK output failed validation: {error}. Package: {}. Log: {}",
                    package.display(),
                    log.display()
                ));
            }
            return Err(format!("SDK produced no validated package within 20 minutes; check Steam launch confirmation. Log: {}", log.display()));
        }
        sdk_report_error(&build)?;
        thread::sleep(Duration::from_secs(2));
    }
    let file_count =
        validate_package(&package).map_err(|e| format!("{e}. Log: {}", log.display()))?;
    let receipt = BuildReceipt {
        project: project.to_string_lossy().into(),
        package: package.to_string_lossy().into(),
        log: log.to_string_lossy().into(),
        file_count,
    };
    fs::write(
        build.join("build-receipt.json"),
        serde_json::to_vec_pretty(&receipt).map_err(err)?,
    )
    .map_err(err)?;
    Ok(receipt)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct InstallReceipt {
    pub path: String,
    pub backup: String,
    pub file_count: usize,
    pub restart_required: bool,
}
pub fn install(package: &Path, community: &Path, project: &Path) -> Result<InstallReceipt, String> {
    let package = package.canonicalize().map_err(err)?;
    let project = project.canonicalize().map_err(err)?;
    if !package.starts_with(&project) {
        return Err("Compiled package must belong to the exported project".into());
    }
    let count = validate_package(&package)?;
    let community = community.canonicalize().map_err(err)?;
    if !community.file_name().is_some_and(|n| {
        n.eq_ignore_ascii_case("Community") || n.eq_ignore_ascii_case("Community2024")
    }) {
        return Err("Select the simulator Community directory".into());
    }
    let name = package
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or("Invalid package name")?;
    if !(name.starts_with("zz-uap-") || name.starts_with("uap-")) {
        return Err("Invalid UAP package name".into());
    }
    let id = uuid::Uuid::new_v4().to_string();
    // Keep backups on Community's volume so atomic renames also work when
    // the source project is on D: and the simulator is on E:.
    let backup = community
        .parent()
        .ok_or("Community has no parent directory")?
        .join("UAP-Backups")
        .join(&id);
    fs::create_dir_all(&backup).map_err(err)?;
    let source_files = files(&package)?;
    let cfgs: Vec<_> = source_files
        .iter()
        .filter(|p| p.file_name().is_some_and(|n| n == "sim.cfg"))
        .map(|p| p.strip_prefix(&package).unwrap().to_path_buf())
        .collect();
    let target = community.join(name);
    let stage = community.join(format!(".uap-stage-{id}"));
    fs::create_dir(&stage).map_err(err)?;
    for file in source_files {
        let rel = file.strip_prefix(&package).map_err(err)?;
        let to = stage.join(rel);
        fs::create_dir_all(to.parent().unwrap()).map_err(err)?;
        fs::copy(file, to).map_err(err)?;
    }
    validate_package(&stage)?;
    let mut previous = Vec::new();
    let siblings = ["Community", "Community2024"]
        .into_iter()
        .map(|name| community.parent().unwrap().join(name))
        .filter(|dir| {
            !dir.file_name()
                .unwrap()
                .eq_ignore_ascii_case(community.file_name().unwrap())
                && dir.is_dir()
        });
    for dir in std::iter::once(community.clone()).chain(siblings) {
        for e in fs::read_dir(dir).map_err(err)? {
            let candidate = e.map_err(err)?.path();
            if candidate == stage || !candidate.is_dir() {
                continue;
            }
            let owned = candidate
                .file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|n| n.starts_with("zz-uap-") || n.starts_with("uap-"))
                && read_json(&candidate.join("manifest.json"))
                    .map(|m| m["creator"] == "UAP")
                    .unwrap_or(false);
            if owned && cfgs.iter().any(|p| candidate.join(p).is_file()) {
                previous.push(candidate)
            }
        }
    }
    if target.exists() && !previous.contains(&target) {
        return Err("Target folder is not a managed UAP package".into());
    }
    fs::write(
        backup.join("transaction.json"),
        serde_json::to_vec_pretty(
            &json!({"status":"prepared","newPackage":target,"previous":previous}),
        )
        .map_err(err)?,
    )
    .map_err(err)?;
    let mut moved: Vec<(PathBuf, PathBuf)> = Vec::new();
    let operation = (|| {
        for old in &previous {
            let parent = old.parent().unwrap();
            let backup_dir = if parent == community {
                backup.clone()
            } else {
                backup.join(parent.file_name().unwrap())
            };
            fs::create_dir_all(&backup_dir).map_err(err)?;
            let saved = backup_dir.join(old.file_name().unwrap());
            fs::rename(old, &saved).map_err(err)?;
            moved.push((old.clone(), saved));
        }
        fs::rename(&stage, &target).map_err(err)
    })();
    if let Err(e) = operation {
        for (old, saved) in moved.iter().rev() {
            let _ = fs::rename(saved, old);
        }
        return Err(format!(
            "Install failed and previous packages restored: {e}"
        ));
    }
    fs::write(
        backup.join("transaction.json"),
        serde_json::to_vec_pretty(
            &json!({"status":"installed","newPackage":target,"previous":previous}),
        )
        .map_err(err)?,
    )
    .map_err(err)?;
    Ok(InstallReceipt {
        path: target.to_string_lossy().into(),
        backup: backup.to_string_lossy().into(),
        file_count: count,
        restart_required: true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn recognizes_full_partial_and_legacy_sdk_folders() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path();
        let put = |file: &str, text: &str| {
            let path = root.join(file);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, text).unwrap();
        };
        put(PACKAGE_TOOL, "");
        assert!(!inspect_sdk(root).is_msfs_2024);
        assert!(!inspect_sdk(root).package_tool);
        fs::create_dir_all(root.join("ModelBehaviorDefs/Asobo_EX1")).unwrap();
        put("version.txt", "1.8.1\r\n2603316\r\n");
        let partial = inspect_sdk(root);
        assert_eq!(partial.version.as_deref(), Some("1.8.1"));
        assert!(partial.package_tool);
        assert!(!partial.blender_exporter);
        put(BLENDER_ADDON, "");
        let complete = detect_sdk(Some(root)).unwrap();
        assert!(complete.is_msfs_2024 && complete.package_tool && complete.blender_exporter);
        fs::remove_file(root.join(PACKAGE_TOOL)).unwrap();
        let missing_tool = inspect_sdk(root);
        assert!(!missing_tool.package_tool && missing_tool.blender_exporter);
    }
    #[test]
    #[cfg(windows)]
    fn sdk_arguments_use_conventional_windows_paths() {
        assert_eq!(
            sdk_path(Path::new(r"\\?\D:\project\UAP.xml")),
            PathBuf::from(r"D:\project\UAP.xml")
        );
        assert_eq!(
            sdk_path(Path::new(r"\\?\UNC\server\share\UAP.xml")),
            PathBuf::from(r"\\server\share\UAP.xml")
        );
    }
    #[test]
    fn paths_reject_traversal() {
        for p in ["../model.bin", "C:/model", "/root", "model/../x", ""] {
            assert!(relative(p).is_err(), "{p}")
        }
        assert!(relative("SimObjects/Airplanes/model.bin").is_ok());
    }
    #[test]
    fn missing_compiled_material_dependency_blocks_install() {
        let t = tempfile::tempdir().unwrap();
        fs::write(t.path().join("manifest.json"), r#"{"creator":"UAP"}"#).unwrap();
        let cfg = b"title=x";
        fs::write(t.path().join("sim.cfg"), cfg).unwrap();
        let doc =
            br#"{"materials":[{"pbrMetallicRoughness":{}}],"images":[{"uri":"missing.ktx2"}]}"#;
        fs::write(t.path().join("model.gltf"), doc).unwrap();
        fs::write(t.path().join("layout.json"),serde_json::to_vec(&json!({"content":[{"path":"sim.cfg","size":cfg.len()},{"path":"model.gltf","size":doc.len()}]})).unwrap()).unwrap();
        assert!(validate_package(t.path())
            .unwrap_err()
            .contains("missing.ktx2"));
    }
    #[test]
    fn installs_and_backs_up_only_the_managed_target() {
        let temp = tempfile::tempdir().unwrap();
        let project = temp.path().join("project");
        let package = project.join("zz-uap-new");
        let community = temp.path().join("sim/Community");
        let cfg_path = "SimObjects/Airplanes/ZGSZ-JETWAY/sim.cfg";
        let model_path = "SimObjects/Airplanes/ZGSZ-JETWAY/model/jetway.gltf";
        fs::create_dir_all(package.join("SimObjects/Airplanes/ZGSZ-JETWAY/model")).unwrap();
        let cfg = b"[fltsim.0]\ntitle=ZGSZ_JETWAY";
        let model = br#"{"materials":[{"pbrMetallicRoughness":{}}]}"#;
        fs::write(package.join(cfg_path), cfg).unwrap();
        fs::write(package.join(model_path), model).unwrap();
        fs::write(package.join("manifest.json"), br#"{"creator":"UAP"}"#).unwrap();
        fs::write(
            package.join("layout.json"),
            serde_json::to_vec(&json!({"content":[
                {"path":cfg_path,"size":cfg.len()},{"path":model_path,"size":model.len()}
            ]}))
            .unwrap(),
        )
        .unwrap();
        for name in ["zz-uap-old", "zgsz-original"] {
            let old = community.join(name);
            fs::create_dir_all(old.join("SimObjects/Airplanes/ZGSZ-JETWAY")).unwrap();
            fs::write(old.join(cfg_path), b"original configuration").unwrap();
            fs::write(old.join("manifest.json"), br#"{"creator":"UAP"}"#).unwrap();
        }
        let receipt = install(&package, &community, &project).unwrap();
        assert!(community.join("zz-uap-new").is_dir());
        assert!(!community.join("zz-uap-old").exists());
        assert_eq!(
            fs::read(community.join("zgsz-original").join(cfg_path)).unwrap(),
            b"original configuration"
        );
        assert!(Path::new(&receipt.backup)
            .join("zz-uap-old")
            .join(cfg_path)
            .is_file());
        assert!(!Path::new(&receipt.backup).starts_with(community.canonicalize().unwrap()));
        assert_eq!(validate_package(Path::new(&receipt.path)).unwrap(), 2);
    }
}
