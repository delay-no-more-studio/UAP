mod airports;
mod bgl;
pub mod blender;
mod export;
#[cfg(windows)]
mod prerequisites;
mod sdk;
pub use export::{ExportFile, ExportReceipt, ExportStore};

#[cfg(feature = "desktop")]
#[tauri::command]
async fn export_project(
    parent: String,
    name: String,
    files: Vec<ExportFile>,
    state: tauri::State<'_, ExportStore>,
) -> Result<ExportReceipt, String> {
    state.export(std::path::Path::new(&parent), &name, files)
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn undo_export(token: String, state: tauri::State<'_, ExportStore>) -> Result<(), String> {
    state.undo(&token)
}
#[cfg(feature = "desktop")]
#[tauri::command]
fn find_blender() -> Option<String> {
    blender::find_blender()
}
#[cfg(feature = "desktop")]
#[tauri::command]
fn bundled_t3_model() -> Option<String> {
    let exe = std::env::current_exe().ok()?;
    let model = exe.parent()?.join("Models").join("UAP-T3.blend");
    model.is_file().then(|| model.to_string_lossy().into_owned())
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn inspect_prepared_source(
    source: String,
    executable: Option<String>,
) -> Option<blender::PreparedSource> {
    tauri::async_runtime::spawn_blocking(move || {
        let executable = executable.or_else(blender::find_blender)?;
        blender::prepared_source(std::path::Path::new(&source), std::path::Path::new(&executable))
    })
    .await
    .ok()
    .flatten()
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn scan_airports(root: Option<String>) -> Result<airports::Catalog, String> {
    tauri::async_runtime::spawn_blocking(move || {
        airports::scan(root.as_deref().map(std::path::Path::new))
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn describe_jetway(path: String) -> Result<airports::Target, String> {
    tauri::async_runtime::spawn_blocking(move || {
        airports::describe(std::path::Path::new(&path), "Manual".into())
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn read_jetway_files(path: String) -> Result<Vec<blender::ConvertedFile>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        blender::read_jetway_files(std::path::Path::new(&path))
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
#[tauri::command]
fn create_workspace(app: tauri::AppHandle) -> Result<String, String> {
    use tauri::Manager;
    let job = app
        .path()
        .app_local_data_dir()
        .map_err(|e| e.to_string())?
        .join("jobs")
        .join(uuid::Uuid::new_v4().to_string());
    std::fs::create_dir_all(&job).map_err(|e| e.to_string())?;
    Ok(job.to_string_lossy().into_owned())
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn inspect_msfs_sdk(root: Option<String>) -> Result<Option<sdk::SdkStatus>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        sdk::detect_sdk(root.as_deref().map(std::path::Path::new))
    })
    .await
    .map_err(|e| e.to_string())
}
#[cfg(feature = "desktop")]
#[tauri::command]
fn sdk_installer_runtime_ready() -> bool {
    #[cfg(windows)]
    return prerequisites::windows_desktop_runtime_installed();
    #[cfg(not(windows))]
    false
}
#[cfg(feature = "desktop")]
#[tauri::command]
fn open_vendor_download(dependency: String) -> Result<(), String> {
    #[cfg(windows)]
    return prerequisites::open_vendor_download(&dependency);
    #[cfg(not(windows))]
    Err(format!("{} setup is supported on Windows", dependency))
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn install_sdk_core(progress: tauri::ipc::Channel<String>) -> Result<bool, String> {
    #[cfg(windows)]
    return tauri::async_runtime::spawn_blocking(move || {
        prerequisites::install_sdk_core(|stage| {
            let _ = progress.send(stage.to_owned());
        })
    })
    .await
    .map_err(|e| e.to_string())?;
    #[cfg(not(windows))]
    {
        let _ = progress;
        Err("MSFS 2024 SDK setup is supported on Windows".into())
    }
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn convert_blend(
    source: String,
    target_sim_object: String,
    executable: String,
    destination: String,
    sdk: Option<String>,
) -> Result<blender::Conversion, String> {
    tauri::async_runtime::spawn_blocking(move || {
        blender::convert(
            std::path::Path::new(&source),
            std::path::Path::new(&target_sim_object),
            std::path::Path::new(&executable),
            std::path::Path::new(&destination),
            sdk.as_deref().map(std::path::Path::new),
        )
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn compile_project(
    project: String,
    sdk: String,
    use_steam: Option<bool>,
) -> Result<sdk::BuildReceipt, String> {
    tauri::async_runtime::spawn_blocking(move || {
        sdk::compile(
            std::path::Path::new(&project),
            std::path::Path::new(&sdk),
            use_steam.unwrap_or(false),
        )
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
#[tauri::command]
async fn install_package(
    package: String,
    community: String,
    project: String,
) -> Result<sdk::InstallReceipt, String> {
    tauri::async_runtime::spawn_blocking(move || {
        sdk::install(
            std::path::Path::new(&package),
            std::path::Path::new(&community),
            std::path::Path::new(&project),
        )
    })
    .await
    .map_err(|e| e.to_string())?
}
#[cfg(feature = "desktop")]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(ExportStore::default())
        .invoke_handler(tauri::generate_handler![
            export_project,
            undo_export,
            find_blender,
            bundled_t3_model,
            inspect_prepared_source,
            scan_airports,
            describe_jetway,
            read_jetway_files,
            create_workspace,
            inspect_msfs_sdk,
            sdk_installer_runtime_ready,
            open_vendor_download,
            install_sdk_core,
            convert_blend,
            compile_project,
            install_package
        ])
        .run(tauri::generate_context!())
        .expect("UAP desktop runtime failed");
}
