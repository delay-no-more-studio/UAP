use serde::Serialize;
use std::{
    collections::{BTreeMap, HashMap},
    fs,
    path::{Component, Path, PathBuf},
};

// MSFS 2024 VFS SimObject categories. A jetway's IK declarations, rather
// than the folder name, distinguish it from other SimObjects.
const CATEGORIES: [&str; 8] = [
    "Airplanes",
    "Animals",
    "Boats",
    "GroundVehicles",
    "Humans",
    "Landmarks",
    "Misc",
    "ProceduralCharacters",
];
const PACKAGE_ROOTS: [&str; 5] = [
    "Community",
    "Community2024",
    "Official2024",
    "Official2020",
    "StreamedPackages",
];

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Target {
    path: PathBuf,
    folder: String,
    category: &'static str,
    package: String,
    label: String,
    icao: Option<String>,
    origin: String,
    title: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct AirportModel {
    title: Option<String>,
    placements: usize,
    target_paths: Vec<PathBuf>,
}

#[derive(Serialize)]
struct AirportReferences {
    icao: String,
    name: String,
    models: Vec<AirportModel>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Catalog {
    root: Option<PathBuf>,
    community: Option<PathBuf>,
    steam: bool,
    targets: Vec<Target>,
    airport_references: Vec<AirportReferences>,
}

fn dirs(path: &Path) -> impl Iterator<Item = PathBuf> {
    fs::read_dir(path)
        .into_iter()
        .flatten()
        .filter_map(Result::ok)
        .map(|entry| entry.path())
        .filter(|path| path.is_dir())
}

fn packages_path(config: &Path) -> Option<PathBuf> {
    fs::read_to_string(config).ok()?.lines().find_map(|line| {
        let path = line.trim().strip_prefix("InstalledPackagesPath ")?.trim();
        Some(PathBuf::from(path.trim_matches('"')))
    })
}

fn default_root() -> Option<(PathBuf, bool)> {
    let steam = std::env::var_os("APPDATA")
        .map(|p| PathBuf::from(p).join("Microsoft Flight Simulator 2024/UserCfg.opt"));
    let store = std::env::var_os("LOCALAPPDATA").map(|p| {
        PathBuf::from(p).join("Packages/Microsoft.Limitless_8wekyb3d8bbwe/LocalCache/UserCfg.opt")
    });
    [(steam, true), (store, false)]
        .into_iter()
        .find_map(|(config, steam)| {
            let root = packages_path(&config?)?;
            root.is_dir().then_some((root, steam))
        })
}

fn airport_code(package: &str, folder: &str) -> Option<String> {
    let segments = |s: &str| s.split(['-', '_']).map(str::to_owned).collect::<Vec<_>>();
    let parts = segments(package);
    let candidates = parts
        .windows(2)
        .filter(|pair| pair[0].eq_ignore_ascii_case("airport"))
        .map(|pair| pair[1].as_str())
        .chain(parts.first().map(String::as_str));
    let bridge_parts = segments(folder);
    candidates
        .chain(bridge_parts.first().map(String::as_str))
        .find(|code| {
            code.len() == 4
                && code.bytes().all(|b| b.is_ascii_alphabetic())
                && !matches!(
                    code.to_ascii_lowercase().as_str(),
                    "fs20" | "base" | "asob" | "mks " | "uap " | "misc" | "pack"
                )
        })
        .map(str::to_ascii_uppercase)
}

fn name(path: &Path) -> Option<&str> {
    path.file_name()?.to_str()
}

fn is_jetway(path: &Path) -> bool {
    path.join("sim.cfg").is_file()
        && fs::read_dir(path.join("model"))
            .into_iter()
            .flatten()
            .filter_map(Result::ok)
            .filter(|entry| {
                entry
                    .path()
                    .extension()
                    .is_some_and(|ext| ext.eq_ignore_ascii_case("xml"))
            })
            .any(|entry| {
                fs::read_to_string(entry.path()).is_ok_and(|xml| {
                    ["IK_MainHandle", "IK_SecondaryHandle", "IK_WheelsGroundLock"]
                        .iter()
                        .all(|handle| xml.contains(handle))
                })
            })
}

fn container_title(path: &Path) -> Option<String> {
    let content = fs::read_to_string(path.join("sim.cfg")).ok()?;
    let mut is_livery = false;
    for line in content.lines() {
        let line = line.trim().trim_start_matches('\u{feff}');
        if line.starts_with('[') {
            is_livery = line.eq_ignore_ascii_case("[fltsim.0]");
        }
        if is_livery {
            if let Some((key, value)) = line.split_once('=') {
                let value = value.trim().trim_matches('"');
                if key.trim().eq_ignore_ascii_case("title") && !value.is_empty() {
                    return Some(value.to_owned());
                }
            }
        }
    }
    None
}

fn airport_files(package: &Path) -> Option<Vec<PathBuf>> {
    let layout = fs::read(package.join("layout.json")).ok()?;
    let layout: serde_json::Value = serde_json::from_slice(&layout).ok()?;
    let files = layout["content"].as_array()?;
    Some(
        files
            .iter()
            .filter_map(|entry| {
                let value = entry["path"].as_str()?.replace('\\', "/");
                let path = Path::new(&value);
                let (prefix, _) = value.split_once('/')?;
                if !prefix.eq_ignore_ascii_case("scenery")
                    || !path
                        .extension()
                        .is_some_and(|ext| ext.eq_ignore_ascii_case("bgl"))
                    || path
                        .components()
                        .any(|component| !matches!(component, Component::Normal(_)))
                {
                    return None;
                }
                Some(package.join(path))
            })
            .collect(),
    )
}

fn resolve_airports(
    airports: Vec<crate::bgl::Airport>,
    targets: &[Target],
) -> Vec<AirportReferences> {
    let mut by_title: HashMap<String, Vec<PathBuf>> = HashMap::new();
    for target in targets {
        if let Some(title) = &target.title {
            by_title
                .entry(title.to_ascii_lowercase())
                .or_default()
                .push(target.path.clone());
        }
    }
    let mut by_airport: BTreeMap<String, AirportReferences> = BTreeMap::new();
    for airport in airports
        .into_iter()
        .filter(|airport| !airport.jetways.is_empty())
    {
        let result = by_airport
            .entry(airport.icao.clone())
            .or_insert_with(|| AirportReferences {
                name: airport.name.clone().unwrap_or_else(|| airport.icao.clone()),
                icao: airport.icao,
                models: Vec::new(),
            });
        let mut models = BTreeMap::new();
        for title in airport.jetways {
            *models.entry(title).or_insert(0) += 1;
        }
        for (title, placements) in models {
            if let Some(model) = result.models.iter_mut().find(|model| model.title == title) {
                // Different installed copies of the same BGL may describe the same stands.
                model.placements = model.placements.max(placements);
                continue;
            }
            let target_paths = title
                .as_ref()
                .and_then(|title| by_title.get(&title.to_ascii_lowercase()))
                .cloned()
                .unwrap_or_default();
            result.models.push(AirportModel {
                title,
                placements,
                target_paths,
            });
        }
    }
    by_airport.into_values().collect()
}

pub fn describe(path: &Path, origin: String) -> Result<Target, String> {
    let category = path
        .parent()
        .and_then(name)
        .and_then(|value| {
            CATEGORIES
                .into_iter()
                .find(|category| value.eq_ignore_ascii_case(category))
        })
        .ok_or("Select a jetway folder inside SimObjects")?;
    let objects = path
        .parent()
        .and_then(Path::parent)
        .filter(|p| name(p).is_some_and(|value| value.eq_ignore_ascii_case("SimObjects")))
        .ok_or("Select a jetway folder inside SimObjects")?;
    let package_path = objects.parent().ok_or("No package folder found")?;
    let package = name(package_path).ok_or("Invalid package name")?.to_owned();
    let folder = name(path).ok_or("Invalid jetway name")?.to_owned();
    if !is_jetway(path) {
        return Err(
            "The folder must contain a readable sim.cfg and a model with MSFS jetway IK controls"
                .into(),
        );
    }
    let label = fs::read(package_path.join("manifest.json"))
        .ok()
        .and_then(|data| serde_json::from_slice::<serde_json::Value>(&data).ok())
        .and_then(|data| {
            data["title"]
                .as_str()
                .filter(|s| !s.trim().is_empty())
                .map(str::to_owned)
        })
        .unwrap_or_else(|| package.clone());
    let icao = airport_code(&package, &folder);
    Ok(Target {
        path: path.to_path_buf(),
        folder,
        category,
        package,
        label,
        icao,
        origin,
        title: container_title(path),
    })
}

pub fn scan(selected: Option<&Path>) -> Result<Catalog, String> {
    let auto = default_root();
    let steam = auto.as_ref().is_some_and(|(_, steam)| *steam);
    let root = match selected {
        Some(path) if !path.is_dir() => return Err("MSFS packages directory is unavailable".into()),
        Some(path)
            if name(path).is_some_and(|part| {
                PACKAGE_ROOTS
                    .iter()
                    .any(|root| part.eq_ignore_ascii_case(root))
            }) =>
        {
            path.parent().map(Path::to_path_buf)
        }
        Some(path) => Some(path.to_path_buf()),
        None => auto.map(|(path, _)| path),
    };
    let mut targets = Vec::new();
    let mut airports = Vec::new();
    let mut community = None;
    if let Some(root) = &root {
        community = ["Community2024", "Community"]
            .into_iter()
            .map(|part| root.join(part))
            .find(|p| p.is_dir());
        if community.is_none() && !PACKAGE_ROOTS.iter().any(|part| root.join(part).is_dir()) {
            return Err("Select the MSFS Packages folder or its Community subfolder".into());
        }
        for group in PACKAGE_ROOTS {
            let parent = root.join(group);
            let branches = std::iter::once(parent.clone())
                .chain(["Steam", "OneStore"].map(|n| parent.join(n)));
            for package in branches.flat_map(|branch| dirs(&branch)) {
                if name(&package).is_some_and(|s| s.starts_with("zz-uap-") || s.starts_with("uap-"))
                {
                    continue;
                }
                for path in airport_files(&package).into_iter().flatten() {
                    airports.extend(crate::bgl::airports(&path).into_iter().flatten());
                }
                for category in CATEGORIES {
                    targets.extend(
                        dirs(&package.join("SimObjects").join(category))
                            .filter_map(|path| describe(&path, group.into()).ok()),
                    );
                }
            }
        }
    }
    targets.sort_by(|a, b| {
        (&a.icao, &a.label, &a.folder, &a.path).cmp(&(&b.icao, &b.label, &b.folder, &b.path))
    });
    let airport_references = resolve_airports(airports, &targets);
    Ok(Catalog {
        root,
        community,
        steam,
        targets,
        airport_references,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scans_community_and_local_official_jetways_without_selecting_uap_overlays() {
        let dir = tempfile::tempdir().unwrap();
        for (package, category) in [
            ("Community/zgsz-shenzhenbaoan(24)", "Airplanes"),
            ("Community2024/zz-uap-test", "Airplanes"),
            ("Official2024/Steam/asobo-airport-egll-heathrow", "Misc"),
            ("Community/samscene3d-airport-zsam-xiamen", "Landmarks"),
        ] {
            let bridge = dir
                .path()
                .join(package)
                .join("SimObjects")
                .join(category)
                .join("Jetway");
            fs::create_dir_all(bridge.join("model")).unwrap();
            fs::write(bridge.join("sim.cfg"), "").unwrap();
            fs::write(
                bridge.join("model/jetway.xml"),
                "IK_MainHandle IK_SecondaryHandle IK_WheelsGroundLock",
            )
            .unwrap();
        }
        let result = scan(Some(dir.path())).unwrap();
        assert_eq!(result.community, Some(dir.path().join("Community2024")));
        assert_eq!(result.targets.len(), 3);
        assert_eq!(result.targets[0].icao.as_deref(), Some("EGLL"));
        assert_eq!(result.targets[1].icao.as_deref(), Some("ZGSZ"));
        assert_eq!(result.targets[2].icao.as_deref(), Some("ZSAM"));
        assert_eq!(result.targets[2].category, "Landmarks");
    }

    #[test]
    fn leaves_a_shared_jetway_untagged() {
        assert_eq!(
            airport_code("asobo-simobjects-jetways", "Asobo_Jetway"),
            None
        );
    }

    #[test]
    fn resolves_a_cross_package_title_and_keeps_unavailable_models_visible() {
        let dir = tempfile::tempdir().unwrap();
        let bridge = dir.path().join("other-airport/SimObjects/Landmarks/Bridge");
        fs::create_dir_all(bridge.join("model")).unwrap();
        fs::write(bridge.join("sim.cfg"), "[FLTSIM.0]\ntitle=Shared_Bridge\n").unwrap();
        fs::write(
            bridge.join("model/bridge.xml"),
            "IK_MainHandle IK_SecondaryHandle IK_WheelsGroundLock",
        )
        .unwrap();
        let airports = resolve_airports(
            vec![crate::bgl::Airport {
                icao: "TEST".into(),
                name: Some("Test airport".into()),
                jetways: vec![
                    Some("shared_bridge".into()),
                    Some("Missing".into()),
                    Some("Missing".into()),
                ],
            }],
            &[describe(&bridge, "Community".into()).unwrap()],
        );
        assert_eq!(airports[0].icao, "TEST");
        assert_eq!(airports[0].models[0].title.as_deref(), Some("Missing"));
        assert_eq!(airports[0].models[0].placements, 2);
        assert!(airports[0].models[0].target_paths.is_empty());
        assert_eq!(airports[0].models[1].target_paths, vec![bridge]);
    }

    #[test]
    #[ignore = "requires the local installed scenery directories"]
    fn reads_installed_zsqz_cross_package_dependencies() {
        let root = std::env::var_os("UAP_AIRPORTS_TEST_ROOT").unwrap();
        let catalog = scan(Some(Path::new(&root))).unwrap();
        let airport = catalog
            .airport_references
            .iter()
            .find(|airport| airport.icao == "ZSQZ")
            .unwrap();
        let records: Vec<_> = airport
            .models
            .iter()
            .map(|model| (model.title.as_deref(), model.placements))
            .collect();
        assert_eq!(
            records,
            vec![
                (Some("WF_ZGGG_Jetway_T2_1"), 10),
                (Some("WF_ZGGG_Jetway_T2_1_S"), 3)
            ]
        );
    }
}
