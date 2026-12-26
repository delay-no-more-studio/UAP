use serde_json::Value;
use std::{
    fs,
    os::windows::{ffi::OsStrExt, process::CommandExt},
    path::{Path, PathBuf},
    process::Command,
};

const SDK_SERVER: &str = "https://sdk.flightsimulator.com/msfs2024/files/";
const BLENDER_URL: &str = "https://www.blender.org/download/";
const DOTNET_URL: &str = "https://aka.ms/dotnet/8.0/windowsdesktop-runtime-win-x64.exe";
const SDK_TERMS_URL: &str =
    "https://docs.flightsimulator.com/msfs2024/retail/introduction/sdk-eula/";
const MIN_DOTNET: [u32; 3] = [8, 0, 2];

fn version<const N: usize>(text: &str) -> Option<[u32; N]> {
    let parts = text
        .split('.')
        .map(str::parse::<u32>)
        .collect::<Result<Vec<_>, _>>()
        .ok()?;
    parts.try_into().ok()
}

pub fn windows_desktop_runtime_installed() -> bool {
    let Some(programs) = std::env::var_os("ProgramFiles") else {
        return false;
    };
    let shared = PathBuf::from(programs).join("dotnet/shared/Microsoft.WindowsDesktop.App");
    fs::read_dir(shared)
        .into_iter()
        .flatten()
        .flatten()
        .any(|entry| {
            entry
                .file_name()
                .to_str()
                .and_then(version::<3>)
                .is_some_and(|v| v[0] == 8 && v >= MIN_DOTNET)
                && entry.path().join("System.Windows.Forms.dll").is_file()
        })
}

fn windows_tool(relative: &str) -> Result<Command, String> {
    let root = std::env::var_os("SystemRoot").ok_or("Windows system directory not found")?;
    let exe = PathBuf::from(root).join("System32").join(relative);
    if !exe.is_file() {
        return Err(format!("Windows tool not found: {relative}"));
    }
    let mut command = Command::new(exe);
    command.creation_flags(0x08000000);
    Ok(command)
}

fn curl() -> Result<Command, String> {
    let mut command = windows_tool("curl.exe")?;
    command.args([
        "--disable",
        "--fail",
        "--silent",
        "--show-error",
        "--proto",
        "=https",
        "--connect-timeout",
        "15",
    ]);
    Ok(command)
}

fn resolve_sdk_core(manifest: &Value) -> Result<String, String> {
    let items = manifest["game_versions"]
        .as_array()
        .ok_or("Invalid Microsoft SDK listing")?;
    let path = items
        .iter()
        .filter_map(|item| {
            let game_version = version::<4>(item["version"].as_str()?)?;
            let core = &item["downloads_menu"]["SDK Installer (Core)"];
            let path = core["value"].as_str()?;
            (core["type"] == "DownloadURL").then_some((game_version, path))
        })
        .max_by_key(|&(game_version, _)| game_version)
        .map(|(_, path)| path)
        .ok_or("Microsoft's listing contains no MSFS 2024 SDK Core installer")?;
    let parts: Vec<_> = path.split('/').collect();
    if parts.len() != 3
        || parts[0] != "installers"
        || version::<3>(parts[1]).is_none()
        || parts[2] != format!("MSFS2024_SDK_Core_Installer_{}.zip", parts[1])
    {
        return Err("Microsoft's SDK Core download format was not recognized. Use the simulator's Help menu.".into());
    }
    Ok(format!("{SDK_SERVER}{path}"))
}

fn current_sdk_url() -> Result<String, String> {
    let response = curl()?
        .args(["--max-time", "30", "--max-filesize", "2000000"])
        .arg(format!("{SDK_SERVER}sdk.json"))
        .output()
        .map_err(|e| e.to_string())?;
    if !response.status.success() {
        return Err("Cannot read Microsoft's SDK listing. Check the internet connection, or use the simulator's Help menu.".into());
    }
    let manifest = serde_json::from_slice(&response.stdout).map_err(|e| e.to_string())?;
    resolve_sdk_core(&manifest)
}

fn prepare_sdk_msi(archive: &Path, extraction: &Path, stem: &str) -> Result<PathBuf, String> {
    let status = windows_tool("tar.exe")?
        .args(["-xf"])
        .arg(archive)
        .arg("-C")
        .arg(extraction)
        .output()
        .map_err(|e| e.to_string())?;
    if !status.status.success() {
        return Err("Could not extract the complete SDK Core archive".into());
    }
    let file_name = format!("{stem}.msi");
    let nested = extraction.join(stem).join(&file_name);
    let msi = if nested.is_file() {
        nested
    } else {
        extraction.join(&file_name)
    };
    if !msi.is_file() {
        return Err("Microsoft's archive did not include the expected SDK Core installer".into());
    }
    let signature = windows_tool("WindowsPowerShell/v1.0/powershell.exe")?
        .args(["-NoProfile", "-NonInteractive", "-Command", r#"
$ErrorActionPreference = 'Stop'
$signature = Get-AuthenticodeSignature -LiteralPath $env:UAP_OFFICIAL_SDK_MSI
if ($signature.Status -ne 'Valid' -or
    $signature.SignerCertificate.Subject -notmatch '(^|,\s*)O=(Microsoft Flight Simulator|Microsoft Corporation)(,|$)') { exit 1 }
"#])
        .env_remove("PSModulePath")
        .env("UAP_OFFICIAL_SDK_MSI", &msi).output().map_err(|e| e.to_string())?;
    if !signature.status.success() {
        return Err("Windows could not verify the Microsoft signature on the SDK Core MSI".into());
    }
    Ok(msi)
}

pub fn install_sdk_core(progress: impl Fn(&str)) -> Result<bool, String> {
    if !windows_desktop_runtime_installed() {
        return Err("SDK Core setup requires .NET 8 Desktop Runtime x64 (8.0.2 or newer). Install it from the official link first.".into());
    }
    progress("resolving");
    let url = current_sdk_url()?;
    let stem = url
        .rsplit('/')
        .next()
        .and_then(|name| name.strip_suffix(".zip"))
        .ok_or("Invalid SDK Core filename")?;
    let staging = tempfile::Builder::new()
        .prefix("uap-sdk-core-")
        .tempdir()
        .map_err(|e| e.to_string())?;
    let archive = staging.path().join(format!("{stem}.zip"));
    progress("downloading");
    let downloaded = curl()?
        .args([
            "--max-time",
            "1800",
            "--max-filesize",
            "2000000000",
            "--output",
        ])
        .arg(&archive)
        .arg(&url)
        .output()
        .map_err(|e| e.to_string())?;
    if !downloaded.status.success() {
        return Err("Download of Microsoft's SDK Core archive did not complete".into());
    }
    progress("verifying");
    let extracted = staging.path().join("installer");
    fs::create_dir(&extracted).map_err(|e| e.to_string())?;
    let msi = prepare_sdk_msi(&archive, &extracted, stem)?;
    progress("installing");
    let status = windows_tool("msiexec.exe")?
        .arg("/i")
        .arg(msi)
        .arg("/norestart")
        .status()
        .map_err(|e| e.to_string())?;
    match status.code() {
        Some(0) => Ok(false),
        Some(3010) => Ok(true),
        Some(1602) => Err("SDK Core installation was canceled".into()),
        _ => Err(format!("Microsoft SDK Core installer exited with {status}")),
    }
}

pub fn open_vendor_download(dependency: &str) -> Result<(), String> {
    use windows_sys::Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL};
    let url = match dependency {
        "dotnet" => DOTNET_URL,
        "blender" => BLENDER_URL,
        "sdk-terms" => SDK_TERMS_URL,
        _ => return Err("Unknown dependency".into()),
    };
    let wide: Vec<u16> = std::ffi::OsStr::new(url).encode_wide().chain([0]).collect();
    let result = unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            std::ptr::null(),
            wide.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            SW_SHOWNORMAL,
        )
    };
    if result as isize <= 32 {
        return Err("Windows could not open the official download link".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn chooses_the_newest_official_core_entry_and_bounds_the_download_path() {
        let entry = |version, value| {
            json!({
                "version": version, "downloads_menu":{"SDK Installer (Core)":{"type":"DownloadURL","value":value}}
            })
        };
        let old = entry(
            "1.8.0.0",
            "installers/1.7.3/MSFS2024_SDK_Core_Installer_1.7.3.zip",
        );
        let new = entry(
            "1.10.0.0",
            "installers/1.8.2/MSFS2024_SDK_Core_Installer_1.8.2.zip",
        );
        let url = resolve_sdk_core(&json!({"game_versions":[old, new]})).unwrap();
        assert_eq!(
            url,
            format!("{SDK_SERVER}installers/1.8.2/MSFS2024_SDK_Core_Installer_1.8.2.zip")
        );
        for bad in [
            "https://example.com/install.zip",
            "installers/../MSFS2024_SDK_Core_Installer_...zip",
        ] {
            assert!(resolve_sdk_core(&json!({"game_versions":[entry("1.9.0.0", bad)]})).is_err());
        }
    }

    #[test]
    #[ignore = "requires access to the official manifest and a locally downloaded SDK archive"]
    fn resolves_live_sdk_and_verifies_the_official_local_msi() {
        assert!(current_sdk_url().unwrap().starts_with(SDK_SERVER));
        let archive = PathBuf::from(std::env::var_os("UAP_SDK_TEST_ARCHIVE").unwrap());
        let dir = tempfile::tempdir().unwrap();
        let msi = prepare_sdk_msi(
            &archive,
            dir.path(),
            archive.file_stem().unwrap().to_str().unwrap(),
        )
        .unwrap();
        assert!(msi.parent().unwrap().join("cab1.cab").is_file());
    }
}
