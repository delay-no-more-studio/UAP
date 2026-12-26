use std::{env, fs, path::PathBuf};

fn main() {
    if env::var_os("CARGO_FEATURE_DESKTOP").is_some() {
        // All desktop builds reference the same resource map, including
        // clean CI builds and developer runs without a Tauri CLI overlay.
        println!("cargo:rerun-if-env-changed=UAP_T3_MODEL");
        let model = env::var_os("UAP_T3_MODEL")
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("../assets/blender/UAP-T3.blend"));
        println!("cargo:rerun-if-changed={}", model.display());
        let stage = PathBuf::from("windows/.prerequisites");
        fs::create_dir_all(&stage).expect("create Windows resource directory");
        let dest = stage.join("UAP-T3.blend");
        if !dest.exists() || model.canonicalize().unwrap() != dest.canonicalize().unwrap() {
            fs::copy(&model, dest).expect("stage the T3 Blender model");
        }
        tauri_build::build()
    }
}
