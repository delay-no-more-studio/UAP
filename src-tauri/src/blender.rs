use base64::{engine::general_purpose::STANDARD, Engine};
use serde::Serialize;
use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

const SCRIPT: &str = include_str!("../resources/prepare_universal.py");
const SCENE_EXPORT_SCRIPT: &str = include_str!("../resources/export_blender_scene.py");
const REEXPORT_SCRIPT: &str = include_str!("../resources/reexport_prepared.py");
const MATERIALS_SCRIPT: &str = include_str!("../resources/msfs_materials.py");
const GROUND_SCRIPT: &str = include_str!("../resources/wheel_grounding.py");
const ANIMATION_SCRIPT: &str = include_str!("../resources/jetway_animation.py");
const CANOPY_SCRIPT: &str = include_str!("../resources/jetway_canopy.py");
const CAB_SERVICE_SCRIPT: &str = include_str!("../resources/jetway_cab_service.py");
const T3_SCRIPT: &str = include_str!("../resources/jetway_t3.py");
const TEXTURE_SCRIPT: &str = include_str!("../resources/jetway_textures.py");
const LOD_SCRIPT: &str = include_str!("../resources/jetway_lods.py");
const LONG_TUNNEL_SCRIPT: &str = include_str!("../resources/jetway_long_tunnel.py");
const LIMIT: u64 = 512 * 1024 * 1024;
fn blender_path(path: PathBuf) -> PathBuf {
    // Blender's glTF exporter does not accept Rust's Windows verbatim prefix.
    #[cfg(windows)]
    {
        let text = path.to_string_lossy();
        if let Some(unc) = text.strip_prefix(r"\\?\UNC\") {
            return PathBuf::from(format!(r"\\{unc}"));
        }
        if let Some(local) = text.strip_prefix(r"\\?\") {
            return PathBuf::from(local);
        }
    }
    path
}

#[derive(Serialize)]
pub struct ConvertedFile {
    pub path: String,
    pub data: String,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Conversion {
    pub directory: String,
    pub blend_path: String,
    pub files: Vec<ConvertedFile>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct PreparedSource {
    target: PathBuf,
    original: Option<PathBuf>,
}

fn has_blend_extension(path: &Path) -> bool {
    path.extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("blend"))
}

fn is_blender_executable(path: &Path) -> bool {
    path.is_file()
        && path.file_name().is_some_and(|name| {
            name.eq_ignore_ascii_case("blender.exe") || name.eq_ignore_ascii_case("blender")
        })
}

fn prepared_metadata(source: &Path) -> Option<PreparedSource> {
    let folder = source.parent()?;
    let sidecar = folder.join("SimObject");
    let config = fs::read_to_string(sidecar.join("sim.cfg")).ok()?;
    if !config.lines().any(|line| line.trim() == "adapter=universal_aerobridge_v1")
        || !sidecar.join("model/model.cfg").is_file()
        || !sidecar.join("model/jetway.xml").is_file()
    {
        return None;
    }
    let report: serde_json::Value =
        serde_json::from_slice(&fs::read(folder.join("conversion-report.json")).ok()?).ok()?;
    if report["profile"] != "universal_aerobridge_v1" {
        return None;
    }
    let target = PathBuf::from(report["target_simobject"].as_str()?);
    let original = report["source"].as_str().map(PathBuf::from).filter(|path| {
        path.is_file() && path != source && has_blend_extension(path)
    });
    Some(PreparedSource { target, original })
}

pub fn prepared_source(source: &Path, executable: &Path) -> Option<PreparedSource> {
    if !has_blend_extension(source) || !is_blender_executable(executable) {
        return None;
    }
    let source = blender_path(source.canonicalize().ok()?);
    if !source.is_file() || fs::metadata(&source).ok()?.len() > LIMIT {
        return None;
    }
    let metadata = prepared_metadata(&source)?;
    // Reports belong to packages. Blender identifies the selected file even
    // when an unrelated source file sits beside the same package metadata.
    let mut command = Command::new(executable);
    command
        .args(["--background", "--factory-startup", "--disable-autoexec"])
        .arg(&source)
        .args([
            "--python-exit-code", "1", "--python-expr",
            "import bpy; root = bpy.data.objects.get('UAP_Root'); assert root is not None and root.get('uap_profile') == 'universal_aerobridge_v1' and not any(s.get('uap_t3_review') for s in bpy.data.scenes)",
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command.spawn().ok()?;
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return status.success().then_some(metadata),
            Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(50)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
}

pub fn find_blender() -> Option<String> {
    let mut paths = vec![PathBuf::from(r"D:\Blender\blender.exe")];
    if let Some(programs) = std::env::var_os("ProgramFiles") {
        if let Ok(entries) = fs::read_dir(PathBuf::from(programs).join("Blender Foundation")) {
            let mut installed: Vec<_> = entries
                .flatten()
                .map(|e| e.path().join("blender.exe"))
                .collect();
            installed.sort();
            installed.reverse();
            paths.extend(installed);
        }
    }
    if let Some(path) = std::env::var_os("PATH") {
        paths.extend(std::env::split_paths(&path).map(|p| {
            p.join(if cfg!(windows) {
                "blender.exe"
            } else {
                "blender"
            })
        }));
    }
    paths
        .into_iter()
        .find(|p| p.is_file())
        .map(|p| p.to_string_lossy().into_owned())
}

fn collect(
    root: &Path,
    dir: &Path,
    files: &mut Vec<ConvertedFile>,
    total: &mut u64,
    allow_extra: bool,
) -> Result<(), String> {
    for entry in fs::read_dir(dir).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let meta = fs::symlink_metadata(entry.path()).map_err(|e| e.to_string())?;
        if meta.file_type().is_symlink() {
            return Err("Converted output must not contain links".into());
        }
        if meta.is_dir() {
            collect(root, &entry.path(), files, total, allow_extra)?;
            continue;
        }
        if !meta.is_file() {
            return Err("Invalid converted output".into());
        }
        let path = entry.path();
        let extension = path
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        if ![
            "cfg", "xml", "glb", "gltf", "bin", "png", "jpg", "jpeg", "dds", "ktx2", "json",
        ]
        .contains(&extension.as_str())
        {
            if allow_extra {
                continue;
            }
            return Err("Unexpected converted file type".into());
        }
        *total += meta.len();
        if *total > LIMIT || files.len() >= 10_000 {
            return Err("Converted assets exceed size limit".into());
        }
        let data = fs::read(&path).map_err(|e| e.to_string())?;
        files.push(ConvertedFile {
            path: path
                .strip_prefix(root)
                .map_err(|e| e.to_string())?
                .to_string_lossy()
                .replace('\\', "/"),
            data: STANDARD.encode(data),
        });
    }
    Ok(())
}

pub fn read_jetway_files(path: &Path) -> Result<Vec<ConvertedFile>, String> {
    crate::airports::describe(path, "Manual".into())?;
    let mut files = Vec::new();
    collect(path, path, &mut files, &mut 0, true)?;
    Ok(files)
}

pub fn convert(
    source: &Path,
    target_sim_object: &Path,
    executable: &Path,
    destination: &Path,
    sdk: Option<&Path>,
) -> Result<Conversion, String> {
    if !has_blend_extension(source) {
        return Err("Select a .blend source file".into());
    }
    let source = blender_path(
        source
            .canonicalize()
            .map_err(|e| format!("Source unavailable: {e}"))?,
    );
    if fs::metadata(&source).map_err(|e| e.to_string())?.len() > LIMIT {
        return Err("Blender source exceeds 512 MiB".into());
    }
    if !is_blender_executable(executable) {
        return Err("Select the Blender executable".into());
    }
    let executable = blender_path(executable.canonicalize().map_err(|e| e.to_string())?);
    let target_sim_object = blender_path(
        target_sim_object
            .canonicalize()
            .map_err(|e| format!("Target SimObject unavailable: {e}"))?,
    );
    if !target_sim_object.is_dir()
        || !target_sim_object.join("sim.cfg").is_file()
        || !target_sim_object.join("model").is_dir()
    {
        return Err(
            "Select the target airport jetway SimObject folder containing sim.cfg and model".into(),
        );
    }
    let destination = blender_path(destination.canonicalize().map_err(|e| e.to_string())?);
    if !destination.is_dir() {
        return Err("Select an output folder".into());
    }
    let sdk_status = crate::sdk::detect_sdk(sdk);
    if sdk.is_some()
        && sdk_status
            .as_ref()
            .is_some_and(|status| !status.is_msfs_2024)
    {
        return Err(
            "The selected MSFS 2024 SDK path is unavailable. Choose the SDK root again.".into(),
        );
    }
    let sdk_root = sdk_status
        .filter(|status| status.blender_exporter)
        .map(|status| blender_path(status.root));
    let directory = destination.join(format!("UAP-Universal-{}", uuid::Uuid::new_v4()));
    fs::create_dir(&directory).map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_t3.py"), T3_SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_textures.py"), TEXTURE_SCRIPT).map_err(|e| e.to_string())?;
    let sidecar = source.parent().unwrap_or(Path::new(".")).join("SimObject");
    let report = source
        .parent()
        .unwrap_or(Path::new("."))
        .join("conversion-report.json");
    if prepared_source(&source, &executable).is_some() {
        let prepared = directory.join("prepared");
        let root = prepared.join("SimObject");
        fs::create_dir_all(root.join("model")).map_err(|e| e.to_string())?;
        for relative in ["sim.cfg", "model/model.cfg"] {
            fs::copy(sidecar.join(relative), root.join(relative)).map_err(|e| e.to_string())?;
        }
        let mut model_xml =
            fs::read_to_string(sidecar.join("model/jetway.xml")).map_err(|e| e.to_string())?;
        model_xml = model_xml.replace("jetway.glb", "jetway.gltf");
        model_xml = model_xml.replace(
            "<Include Path=\"Asobo\\Misc\\SimObjects.xml\" />",
            "<Include ModelBehaviorFile=\"Asobo\\Misc\\SimObjects.xml\" />",
        );
        model_xml = model_xml.replace("type=\"Sim\" typeParam=\"AutoPlay\" ", "type=\"Standard\" ");
        fs::write(root.join("model/jetway.xml"), model_xml).map_err(|e| e.to_string())?;
        fs::copy(&report, prepared.join("conversion-report.json")).map_err(|e| e.to_string())?;
        let blend = prepared.join("universal_aerobridge_uap.blend");
        fs::copy(&source, &blend).map_err(|e| e.to_string())?;
        let script = directory.join("reexport_prepared.py");
        fs::write(&script, REEXPORT_SCRIPT).map_err(|e| e.to_string())?;
        fs::write(directory.join("msfs_materials.py"), MATERIALS_SCRIPT)
            .map_err(|e| e.to_string())?;
        fs::write(directory.join("jetway_animation.py"), ANIMATION_SCRIPT)
            .map_err(|e| e.to_string())?;
        fs::write(directory.join("jetway_lods.py"), LOD_SCRIPT).map_err(|e| e.to_string())?;
        fs::write(directory.join("jetway_cab_service.py"), CAB_SERVICE_SCRIPT)
            .map_err(|e| e.to_string())?;
        let log_path = directory.join("conversion.log");
        let log = fs::File::create(&log_path).map_err(|e| e.to_string())?;
        let mut command = Command::new(&executable);
        command
            .args(["--background", "--factory-startup", "--disable-autoexec"])
            .arg(&source)
            .args(["--python-exit-code", "1", "--python"])
            .arg(&script)
            .arg("--")
            .arg(root.join("model"));
        if let Some(sdk) = &sdk_root {
            command.arg(sdk);
        } else {
            command.arg("-");
        }
        command.arg(&target_sim_object).arg(&blend);
        command
            .stdin(Stdio::null())
            .stdout(log.try_clone().map_err(|e| e.to_string())?)
            .stderr(log);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .spawn()
            .map_err(|e| format!("Cannot start Blender: {e}"))?;
        let start = Instant::now();
        let status = loop {
            match child.try_wait() {
                Ok(Some(status)) => break status,
                Ok(None) => {}
                Err(e) => {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(e.to_string());
                }
            }
            if start.elapsed() > Duration::from_secs(600) {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!(
                    "Blender re-export timed out. Log: {}",
                    log_path.display()
                ));
            }
            thread::sleep(Duration::from_millis(250));
        };
        if !status.success() {
            let content = fs::read_to_string(&log_path).unwrap_or_default();
            return Err(format!(
                "已识别 UAP 生成的 Blender 副本，但重新导出 glTF 失败。\n{}\nLog: {}",
                content
                    .lines()
                    .rev()
                    .take(14)
                    .collect::<Vec<_>>()
                    .into_iter()
                    .rev()
                    .collect::<Vec<_>>()
                    .join("\n"),
                log_path.display()
            ));
        }
        let mut files = Vec::new();
        collect(&root, &root, &mut files, &mut 0, false)?;
        return Ok(Conversion {
            directory: root.to_string_lossy().into_owned(),
            blend_path: blend.to_string_lossy().into_owned(),
            files,
        });
    }
    // Logs/helper live outside the adapter's initially empty output directory.
    let script = directory.join("prepare_universal.py");
    fs::write(&script, SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("export_blender_scene.py"), SCENE_EXPORT_SCRIPT)
        .map_err(|e| e.to_string())?;
    fs::write(directory.join("msfs_materials.py"), MATERIALS_SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("wheel_grounding.py"), GROUND_SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_animation.py"), ANIMATION_SCRIPT)
        .map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_canopy.py"), CANOPY_SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_cab_service.py"), CAB_SERVICE_SCRIPT)
        .map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_lods.py"), LOD_SCRIPT).map_err(|e| e.to_string())?;
    fs::write(directory.join("jetway_long_tunnel.py"), LONG_TUNNEL_SCRIPT)
        .map_err(|e| e.to_string())?;
    let log_path = directory.join("conversion.log");
    let log = fs::File::create(&log_path).map_err(|e| e.to_string())?;
    let prepared = directory.join("prepared");
    let mut command = Command::new(executable);
    command
        .args(["--background", "--factory-startup", "--disable-autoexec"])
        .arg(&source)
        .args(["--python-exit-code", "1", "--python"])
        .arg(&script)
        .arg("--")
        .arg(&prepared);
    if let Some(sdk) = &sdk_root {
        command.arg(sdk);
    } else {
        command.arg("-");
    }
    command.arg(&target_sim_object);
    command
        .stdin(Stdio::null())
        .stdout(log.try_clone().map_err(|e| e.to_string())?)
        .stderr(log);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command
        .spawn()
        .map_err(|e| format!("Cannot start Blender: {e}"))?;
    let start = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) => {}
            Err(e) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(e.to_string());
            }
        }
        if start.elapsed() > Duration::from_secs(600) {
            let _ = child.kill();
            let _ = child.wait();
            return Err(format!(
                "Blender conversion timed out. Log: {}",
                log_path.display()
            ));
        }
        thread::sleep(Duration::from_millis(250));
    };
    if !status.success() {
        let content = fs::read_to_string(&log_path).unwrap_or_default();
        let tail = content
            .lines()
            .rev()
            .take(12)
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .collect::<Vec<_>>()
            .join("\n");
        return Err(format!("Blender conversion failed.\n{tail}\nLog: {}", log_path.display()));
    }
    let root = prepared.join("SimObject");
    let blend = prepared.join("universal_aerobridge_uap.blend");
    if !(root.join("sim.cfg").is_file() || root.join("model/jetway.glb").is_file())
        || !blend.is_file()
        || !prepared.join("conversion-report.json").is_file()
    {
        return Err("Blender did not produce complete output".into());
    }
    let mut files = Vec::new();
    collect(&root, &root, &mut files, &mut 0, false)?;
    Ok(Conversion {
        directory: root.to_string_lossy().into_owned(),
        blend_path: blend.to_string_lossy().into_owned(),
        files,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[ignore = "requires local Blender and non-J19 preview and rig fixtures"]
    fn real_non_j19_conversion() {
        use sha2::{Digest, Sha256};
        let executable = PathBuf::from(std::env::var("UAP_BLENDER").unwrap());
        let destination = PathBuf::from(std::env::var("UAP_OUTPUT").unwrap());
        let target = PathBuf::from(std::env::var("UAP_ZGSZ_SIMOBJECT").unwrap());
        for (input, model, native_rig) in [
            ("UAP_UNRIGGED_BLEND", "model/jetway.glb", false),
            ("UAP_RIGGED_BLEND", "model/jetway.gltf", true),
        ] {
            let source = PathBuf::from(std::env::var(input).unwrap());
            let before = Sha256::digest(fs::read(&source).unwrap());
            let output = convert(&source, &target, &executable, &destination, None).unwrap();
            assert_eq!(before, Sha256::digest(fs::read(&source).unwrap()));
            assert!(output.files.iter().any(|file| file.path == model));
            assert_eq!(output.files.iter().any(|file| file.path == "sim.cfg"), native_rig);
            println!("{input}_OUTPUT={}", output.directory);
        }
    }

    #[test]
    #[ignore = "requires local Blender and a prepared jetway package"]
    fn real_renamed_prepared_conversion() {
        use sha2::{Digest, Sha256};
        let source = PathBuf::from(std::env::var("UAP_PREPARED_BLEND").unwrap());
        let original = PathBuf::from(std::env::var("UAP_BLEND_SOURCE").unwrap());
        let executable = PathBuf::from(std::env::var("UAP_BLENDER").unwrap());
        let prepared = source.parent().unwrap();
        let workspace = tempfile::tempdir_in(std::env::var("UAP_OUTPUT").unwrap()).unwrap();
        let input = workspace.path().join("renamed-package");
        let sidecar = input.join("SimObject");
        fs::create_dir_all(sidecar.join("model")).unwrap();
        for relative in ["sim.cfg", "model/model.cfg", "model/jetway.xml"] {
            fs::copy(prepared.join("SimObject").join(relative), sidecar.join(relative)).unwrap();
        }
        fs::copy(prepared.join("conversion-report.json"), input.join("conversion-report.json")).unwrap();
        let renamed = input.join("深圳 45.7 米长桥.BLEND");
        let adjacent_original = input.join("原始 J19.blend");
        fs::copy(&source, &renamed).unwrap();
        fs::copy(&original, &adjacent_original).unwrap();
        let input_hash = Sha256::digest(fs::read(&renamed).unwrap());

        assert!(prepared_source(&adjacent_original, &executable).is_none());
        let metadata = prepared_source(&renamed, &executable).expect("recognize renamed model");
        let result = convert(&renamed, &metadata.target, &executable, workspace.path(), None).unwrap();
        assert_eq!(input_hash, Sha256::digest(fs::read(&renamed).unwrap()));
        assert!(Path::new(&result.blend_path).is_file());
        assert!(result.files.iter().any(|file| file.path == "model/jetway_LOD4.gltf"));
        assert!(result.files.iter().any(|file| file.path == "model/jetway_LOD5.gltf"));
    }

    #[test]
    #[ignore = "requires local Blender and the user-provided model"]
    fn real_universal_conversion() {
        use sha2::{Digest, Sha256};
        let source = PathBuf::from(std::env::var("UAP_BLEND_SOURCE").unwrap());
        let executable = PathBuf::from(std::env::var("UAP_BLENDER").unwrap());
        let destination = PathBuf::from(std::env::var("UAP_OUTPUT").unwrap());
        let before = Sha256::digest(fs::read(&source).unwrap());
        let target_sim_object = std::env::var("UAP_ZGSZ_SIMOBJECT")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from(r"E:\MSFS Community\Community\zgsz-shenzhenbaoan(24)\SimObjects\Airplanes\ZGSZ-JETWAY"));
        let result = convert(&source, &target_sim_object, &executable, &destination, None).unwrap();
        assert_eq!(before, Sha256::digest(fs::read(&source).unwrap()));
        let gltf_file = result
            .files
            .iter()
            .find(|f| f.path == "model/jetway.gltf")
            .unwrap();
        let gltf = String::from_utf8(STANDARD.decode(&gltf_file.data).unwrap()).unwrap();
        let high_lod: serde_json::Value = serde_json::from_str(&gltf).unwrap();
        let material_report_file = result
            .files
            .iter()
            .find(|file| file.path == "material-export-report.json")
            .expect("the material export report must be included");
        let material_report_text =
            String::from_utf8(STANDARD.decode(&material_report_file.data).unwrap()).unwrap();
        let material_report: serde_json::Value =
            serde_json::from_str(&material_report_text).unwrap();
        for material in material_report["materials"].as_array().unwrap() {
            if material["is_msfs_glass"] == true {
                continue;
            }
            let name = material["name"].as_str().unwrap();
            assert_eq!(
                material["omr_texture_generated"], true,
                "{name} needs an OMR texture"
            );
            let exported = high_lod["materials"]
                .as_array()
                .unwrap()
                .iter()
                .find(|item| item["name"] == name)
                .unwrap_or_else(|| panic!("missing exported material {name}"));
            let texture = &exported["pbrMetallicRoughness"]["metallicRoughnessTexture"];
            assert!(
                texture.is_object(),
                "{name} is missing its metallic/roughness texture"
            );
            let image_index = high_lod["textures"][texture["index"].as_u64().unwrap() as usize]
                ["source"]
                .as_u64()
                .unwrap() as usize;
            let uri = high_lod["images"][image_index]["uri"].as_str().unwrap();
            let file_path = format!("texture/{}", uri.rsplit('/').next().unwrap());
            assert!(
                result.files.iter().any(|file| file.path == file_path),
                "{name}'s OMR texture file {file_path} is missing from the SimObject"
            );
        }
        let vertex_count = |model: &serde_json::Value| -> usize {
            model["meshes"]
                .as_array()
                .unwrap()
                .iter()
                .flat_map(|mesh| mesh["primitives"].as_array().unwrap())
                .map(|primitive| {
                    let position = primitive["attributes"]["POSITION"].as_u64().unwrap() as usize;
                    model["accessors"][position]["count"].as_u64().unwrap() as usize
                })
                .sum()
        };
        let mut previous_lod_vertices = vertex_count(&high_lod);
        for lod_name in ["jetway_LOD1.gltf", "jetway_LOD2.gltf", "jetway_LOD3.gltf"] {
            let lod_file = result
                .files
                .iter()
                .find(|file| file.path == format!("model/{lod_name}"))
                .unwrap_or_else(|| panic!("missing generated LOD {lod_name}"));
            let lod_text = String::from_utf8(STANDARD.decode(&lod_file.data).unwrap()).unwrap();
            let lod: serde_json::Value = serde_json::from_str(&lod_text).unwrap();
            let lod_vertices = vertex_count(&lod);
            assert!(
                lod_vertices < previous_lod_vertices,
                "{lod_name} must be simpler than the preceding LOD ({lod_vertices} >= {previous_lod_vertices})"
            );
            assert!(lod["skins"]
                .as_array()
                .is_some_and(|skins| !skins.is_empty()));
            let bin_name = lod["buffers"][0]["uri"].as_str().unwrap();
            assert!(result
                .files
                .iter()
                .any(|file| file.path == format!("model/{bin_name}")));
            previous_lod_vertices = lod_vertices;
        }
        assert!(gltf.contains("Asobo Studio MSFS2024 Blender I/O"));
        assert!(
            !gltf.contains("\"meshes\":[]"),
            "converted SimObject has no renderable geometry"
        );
        assert!(gltf.contains("\"skins\":["));
        assert!(
            gltf.contains("\"uri\":\"../texture/"),
            "material images must resolve from the SimObject texture folder"
        );
        assert!(gltf.contains("\"alphaMode\":\"BLEND\""));
        assert!(gltf.contains("\"ASOBO_material_glass_v2\""));
        let glass: &serde_json::Value = high_lod["materials"]
            .as_array()
            .unwrap()
            .iter()
            .find(|material| material["name"] == "V05_glass_UAP_Tinted_Bays_ClosedPane")
            .expect("the jetway side glass must be exported as an MSFS material");
        assert_eq!(glass["alphaMode"], "BLEND");
        assert_eq!(glass["pbrMetallicRoughness"]["baseColorFactor"][3], 0.01);
        let source_glass = material_report["materials"]
            .as_array()
            .unwrap()
            .iter()
            .find(|material| material["name"] == glass["name"])
            .unwrap();
        assert_eq!(
            glass["pbrMetallicRoughness"]["roughnessFactor"],
            source_glass["roughness"]
        );
        for channel in 0..3 {
            assert_eq!(
                glass["pbrMetallicRoughness"]["baseColorFactor"][channel],
                source_glass["base_color_factor"][channel]
            );
        }
        assert!(
            !gltf.contains("KHR_materials_transmission"),
            "MSFS Glass must not rely on the unsupported Khronos transmission extension"
        );
        let material_report_file = result
            .files
            .iter()
            .find(|file| file.path == "material-export-report.json")
            .expect("the SimObject material audit report must be included");
        let material_report_text =
            String::from_utf8(STANDARD.decode(&material_report_file.data).unwrap()).unwrap();
        assert!(material_report_text.contains("\"materials\": ["));
        assert!(material_report_text.contains("\"name\": \"V05_glass_UAP_Tinted_Bays_ClosedPane\""));
        assert!(material_report_text.contains("\"base_color_mode\": \"factor\""));
        let conversion_report_text = fs::read_to_string(
            Path::new(&result.blend_path)
                .parent()
                .unwrap()
                .join("conversion-report.json"),
        )
        .unwrap();
        assert!(conversion_report_text.contains("\"anchors_extracted_from_target_model\": true"));
        assert!(conversion_report_text.contains("\"target_native_main_chain_length_m\""));
        let conversion_report: serde_json::Value =
            serde_json::from_str(&conversion_report_text).unwrap();
        let long = &conversion_report["zgsz_chain_fit"]["long_tunnel"];
        if long.is_object() {
            for (metric, expected) in [
                ("minimum_sill_reach_m", 22.7),
                ("maximum_sill_reach_m", 45.7),
            ] {
                assert!((long[metric].as_f64().unwrap() - expected).abs() < 0.01);
            }
            assert_eq!(long["sections"].as_array().unwrap().len(), 3);
        }
        assert!(
            result
                .files
                .iter()
                .any(|file| file.path.starts_with("texture/") && file.path.ends_with(".png")),
            "converted SimObject is missing its source material image"
        );
        assert!(
            result
                .files
                .iter()
                .any(|file| file.path.starts_with("texture/") && file.path.ends_with(".png.xml")),
            "converted SimObject is missing the MSFS TextureLib sidecar"
        );
        assert!(result.files.iter().any(|f| f.path == "model/jetway.bin"));
        let model_info_file = result
            .files
            .iter()
            .find(|f| f.path == "model/jetway.xml")
            .unwrap();
        let model_info =
            String::from_utf8(STANDARD.decode(&model_info_file.data).unwrap()).unwrap();
        for lod_name in [
            "jetway.gltf",
            "jetway_LOD1.gltf",
            "jetway_LOD2.gltf",
            "jetway_LOD3.gltf",
            "jetway_LOD4.gltf",
            "jetway_LOD5.gltf",
        ] {
            assert!(model_info.contains(lod_name));
        }
        assert!(model_info.contains("ModelBehaviorFile=\"Asobo\\Misc\\SimObjects.xml\""));
        assert!(model_info.contains("name=\"UAP_BoardingDoor\""));
        assert_eq!(model_info.matches("type=\"Standard\"").count(), 9);
        for clip in ["UAP_PCA_Connect", "UAP_GPU_Connect"] {
            assert!(!model_info.contains(clip) && !gltf.contains(clip));
        }
        assert!(!model_info.contains("UAP_Z_Linkage_Actuation"));
        for hood in [
            "Left_Bend",
            "Left_Deployment",
            "Right_Bend",
            "Right_Deployment",
            "Top_Horizontal",
            "Top_Vertical",
        ] {
            assert!(model_info.contains(&format!("ASOBO_Jetway_Hood_{hood}")));
        }
        assert!(model_info.contains("ASOBO_Jetway_Wheel_Roll"));
        assert!(model_info.contains("ASOBO_Jetway_Wheel_Orientation"));
        let sim_cfg = result.files.iter().find(|f| f.path == "sim.cfg").unwrap();
        assert!(String::from_utf8(STANDARD.decode(&sim_cfg.data).unwrap())
            .unwrap()
            .contains("category=StaticObject"));
        let model_cfg = result
            .files
            .iter()
            .find(|f| f.path == "model/model.cfg")
            .unwrap();
        assert!(String::from_utf8(STANDARD.decode(&model_cfg.data).unwrap())
            .unwrap()
            .contains("normal=jetway.xml"));
        assert!(Path::new(&result.blend_path).is_file());
        println!("REAL_CONVERSION_SOURCE_DIR={}", result.directory);
    }
    #[test]
    fn rejects_wrong_source_without_creating_output() {
        let dir = tempfile::tempdir().unwrap();
        assert!(convert(
            Path::new("scene.txt"),
            Path::new("target"),
            Path::new("blender.exe"),
            dir.path(),
            None,
        )
        .is_err());
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
    }
    #[test]
    fn collects_only_source_assets_with_relative_paths() {
        let dir = tempfile::tempdir().unwrap();
        fs::create_dir(dir.path().join("model")).unwrap();
        fs::write(dir.path().join("model/jetway.gltf"), b"{}").unwrap();
        let mut files = Vec::new();
        collect(dir.path(), dir.path(), &mut files, &mut 0, false).unwrap();
        let gltf = files
            .iter()
            .find(|file| file.path == "model/jetway.gltf")
            .unwrap();
        assert_eq!(STANDARD.decode(&gltf.data).unwrap(), b"{}");
        fs::write(dir.path().join("unexpected.exe"), b"bad").unwrap();
        assert!(collect(dir.path(), dir.path(), &mut Vec::new(), &mut 0, false).is_err());
    }
}
