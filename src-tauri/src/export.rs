use base64::{engine::general_purpose::STANDARD, Engine};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
    fs,
    io::Write,
    path::{Path, PathBuf},
    sync::Mutex,
};
use uuid::Uuid;

const MAX_BYTES: usize = 512 * 1024 * 1024;
#[derive(Deserialize)]
pub struct ExportFile {
    pub path: String,
    pub data: String,
}
#[derive(Serialize, Clone, Debug)]
pub struct ExportReceipt {
    pub path: String,
    pub token: String,
}
struct Record {
    path: PathBuf,
    files: BTreeMap<PathBuf, String>,
    directories: BTreeSet<PathBuf>,
}
#[derive(Default)]
pub struct ExportStore {
    records: Mutex<HashMap<String, Record>>,
}
fn err(e: impl std::fmt::Display) -> String {
    e.to_string()
}
fn hash(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn safe_path(value: &str) -> Result<PathBuf, String> {
    if value.is_empty() || value.len() > 240 || value.contains(['\\', ':', '\0']) {
        return Err("PATH_UNSAFE".into());
    }
    for part in value.split('/') {
        if part.is_empty()
            || part == "."
            || part == ".."
            || part.ends_with(['.', ' '])
            || part
                .chars()
                .any(|c| c.is_control() || "<>\"|?*".contains(c))
        {
            return Err("PATH_UNSAFE".into());
        }
        let stem = part.split('.').next().unwrap_or("").to_ascii_uppercase();
        if ["CON", "PRN", "AUX", "NUL"].contains(&stem.as_str())
            || (stem.len() == 4
                && (stem.starts_with("COM") || stem.starts_with("LPT"))
                && stem.ends_with(['1', '2', '3', '4', '5', '6', '7', '8', '9']))
        {
            return Err("PATH_UNSAFE".into());
        }
    }
    Ok(PathBuf::from(value))
}
fn inventory(root: &Path) -> Result<(BTreeMap<PathBuf, String>, BTreeSet<PathBuf>), String> {
    if fs::symlink_metadata(root)
        .map_err(err)?
        .file_type()
        .is_symlink()
    {
        return Err("EXPORT_CHANGED".into());
    }
    let mut files = BTreeMap::new();
    let mut dirs = BTreeSet::new();
    let mut pending = vec![root.to_path_buf()];
    let mut bytes = 0u64;
    while let Some(dir) = pending.pop() {
        for item in fs::read_dir(dir).map_err(err)? {
            let entry = item.map_err(err)?;
            let path = entry.path();
            let meta = fs::symlink_metadata(&path).map_err(err)?;
            let relative = path.strip_prefix(root).map_err(err)?.to_path_buf();
            if meta.file_type().is_symlink() {
                return Err("EXPORT_CHANGED".into());
            }
            if meta.is_dir() {
                dirs.insert(relative);
                pending.push(path);
            } else if meta.is_file() {
                bytes += meta.len();
                if bytes > MAX_BYTES as u64 || files.len() >= 10_000 {
                    return Err("EXPORT_CHANGED".into());
                }
                files.insert(relative, hash(&fs::read(path).map_err(err)?));
            } else {
                return Err("EXPORT_CHANGED".into());
            }
        }
    }
    Ok((files, dirs))
}
impl ExportStore {
    pub fn export(
        &self,
        parent: &Path,
        name: &str,
        files: Vec<ExportFile>,
    ) -> Result<ExportReceipt, String> {
        if !(name.starts_with("uap-") || name.starts_with("zz-uap-")) || name.contains('/') {
            return Err("PATH_UNSAFE".into());
        }
        safe_path(name)?;
        if files.is_empty() || files.len() > 10_000 {
            return Err("ASSET_TOO_LARGE".into());
        }
        let mut decoded = Vec::new();
        let mut keys = BTreeSet::new();
        let mut total = 0usize;
        for file in files {
            let path = safe_path(&file.path)?;
            if !keys.insert(file.path.to_lowercase()) {
                return Err("PATH_DUPLICATE".into());
            }
            if file.data.len() > MAX_BYTES / 3 * 4 + 4 {
                return Err("ASSET_TOO_LARGE".into());
            }
            let content = STANDARD.decode(file.data).map_err(err)?;
            total = total.checked_add(content.len()).ok_or("ASSET_TOO_LARGE")?;
            if total > MAX_BYTES {
                return Err("ASSET_TOO_LARGE".into());
            }
            decoded.push((path, content));
        }
        let parent = parent.canonicalize().map_err(err)?;
        if !parent.is_dir() {
            return Err("PARENT_NOT_DIRECTORY".into());
        }
        let root = parent.join(name);
        // create_dir is exclusive: this operation never overwrites an existing export.
        fs::create_dir(&root).map_err(err)?;
        let result = (|| {
            for (path, content) in &decoded {
                let target = root.join(path);
                if let Some(parent) = target.parent() {
                    fs::create_dir_all(parent).map_err(err)?;
                }
                let mut file = fs::OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(target)
                    .map_err(err)?;
                file.write_all(content).map_err(err)?;
                file.sync_all().map_err(err)?;
            }
            let (files, directories) = inventory(&root)?;
            let token = Uuid::new_v4().to_string();
            let receipt = ExportReceipt {
                path: root.to_string_lossy().into_owned(),
                token: token.clone(),
            };
            self.records.lock().map_err(err)?.insert(
                token,
                Record {
                    path: root.clone(),
                    files,
                    directories,
                },
            );
            Ok(receipt)
        })();
        if result.is_err() {
            let _ = fs::remove_dir_all(&root);
        }
        result
    }
    pub fn undo(&self, token: &str) -> Result<(), String> {
        let mut records = self.records.lock().map_err(err)?;
        let record = records.get(token).ok_or("EXPORT_NOT_MANAGED")?;
        if record.path.canonicalize().map_err(err)? != record.path {
            return Err("EXPORT_CHANGED".into());
        }
        let (files, directories) = inventory(&record.path)?;
        if files != record.files || directories != record.directories {
            return Err("EXPORT_CHANGED".into());
        }
        fs::remove_dir_all(&record.path).map_err(err)?;
        records.remove(token);
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn file(path: &str, content: &str) -> ExportFile {
        ExportFile {
            path: path.into(),
            data: STANDARD.encode(content),
        }
    }
    #[test]
    fn exports_and_undoes_only_managed_contents() {
        let tmp = tempfile::tempdir().unwrap();
        fs::write(tmp.path().join("original.xml"), "original").unwrap();
        let store = ExportStore::default();
        let receipt = store
            .export(
                tmp.path(),
                "uap-zsam-test",
                vec![file("PackageSources/airport.xml", "source")],
            )
            .unwrap();
        assert_eq!(
            fs::read_to_string(Path::new(&receipt.path).join("PackageSources/airport.xml"))
                .unwrap(),
            "source"
        );
        store.undo(&receipt.token).unwrap();
        assert!(!Path::new(&receipt.path).exists());
        assert_eq!(
            fs::read_to_string(tmp.path().join("original.xml")).unwrap(),
            "original"
        );
        assert!(store.undo(&receipt.token).is_err());
    }
    #[test]
    fn rejects_paths_and_collisions_before_writing() {
        let tmp = tempfile::tempdir().unwrap();
        let store = ExportStore::default();
        for path in [
            "../escape",
            "/absolute",
            "C:/escape",
            "A\\B",
            "a/CON.txt",
            "a/end.",
            "a//b",
        ] {
            assert!(
                store
                    .export(tmp.path(), "uap-test", vec![file(path, "x")])
                    .is_err(),
                "{path}"
            );
        }
        assert!(store
            .export(
                tmp.path(),
                "uap-test",
                vec![file("A.xml", "x"), file("a.xml", "x")]
            )
            .is_err());
        assert_eq!(fs::read_dir(tmp.path()).unwrap().count(), 0);
    }
    #[test]
    fn never_overwrites_and_refuses_modified_export() {
        let tmp = tempfile::tempdir().unwrap();
        let store = ExportStore::default();
        let receipt = store
            .export(tmp.path(), "uap-test", vec![file("x.xml", "original")])
            .unwrap();
        assert!(store
            .export(tmp.path(), "uap-test", vec![file("x.xml", "changed")])
            .is_err());
        fs::write(Path::new(&receipt.path).join("x.xml"), "user edit").unwrap();
        assert_eq!(store.undo(&receipt.token).unwrap_err(), "EXPORT_CHANGED");
        assert!(Path::new(&receipt.path).exists());
    }
    #[test]
    fn refuses_additional_files_or_directories() {
        let tmp = tempfile::tempdir().unwrap();
        let store = ExportStore::default();
        let receipt = store
            .export(tmp.path(), "uap-test", vec![file("x.xml", "x")])
            .unwrap();
        fs::create_dir(Path::new(&receipt.path).join("user-data")).unwrap();
        assert_eq!(store.undo(&receipt.token).unwrap_err(), "EXPORT_CHANGED");
    }
    #[test]
    fn failed_write_cleans_only_new_export() {
        let tmp = tempfile::tempdir().unwrap();
        let store = ExportStore::default();
        fs::write(tmp.path().join("keep"), "keep").unwrap();
        assert!(store
            .export(
                tmp.path(),
                "uap-test",
                vec![file("a", "file"), file("a/b", "conflict")]
            )
            .is_err());
        assert!(!tmp.path().join("uap-test").exists());
        assert!(tmp.path().join("keep").exists());
    }
    #[cfg(unix)]
    #[test]
    fn refuses_symlinks_during_undo() {
        let tmp = tempfile::tempdir().unwrap();
        let store = ExportStore::default();
        let receipt = store
            .export(tmp.path(), "uap-test", vec![file("x.xml", "x")])
            .unwrap();
        fs::write(tmp.path().join("outside"), "x").unwrap();
        fs::remove_file(Path::new(&receipt.path).join("x.xml")).unwrap();
        std::os::unix::fs::symlink(
            tmp.path().join("outside"),
            Path::new(&receipt.path).join("x.xml"),
        )
        .unwrap();
        assert_eq!(store.undo(&receipt.token).unwrap_err(), "EXPORT_CHANGED");
        assert!(tmp.path().join("outside").exists());
    }
}
