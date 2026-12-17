//! Teaching guide — What it does: Where the host tools and the generated code's headers are.
//! How it fits: Called by crates/recomp/src/lib.rs, crates/recomp/src/pipeline.rs; coordinates with standard library / OS primitives.
//! What to read next: crates/recomp/src/pipeline.rs and apple/vendor/bbcpu/VENDOR.txt.
//!
//! Where the host tools and the generated code's headers are.

use std::path::{Path, PathBuf};

/// Resolve the host tools folder (`uu-scan`, `uu-bbrecomp`, `uu-fuzz-recomp`):
/// 1. `env_override` (`UU_RECOMP_TOOLS`) when set,
/// 2. Bundle-relative beside `exe_dir` (`Contents/MacOS/` when `uu-scan` sits next to `uu-recomp`,
///    or `<exe_dir>/tools/`),
/// 3. Compiled-in `compiled_dir` (`UU_RECOMP_TOOLS_DIR`).
pub fn resolve_tools_dir(
    env_override: Option<PathBuf>,
    exe_dir: Option<&Path>,
    compiled_dir: &Path,
) -> PathBuf {
    if let Some(dir) = env_override.filter(|p| !p.as_os_str().is_empty()) {
        return dir;
    }
    if let Some(dir) = exe_dir {
        if dir.join("uu-scan").is_file() || dir.join("uu-bbrecomp").is_file() {
            return dir.to_path_buf();
        }
        let nested = dir.join("tools");
        if nested.join("uu-scan").is_file() || nested.join("uu-bbrecomp").is_file() {
            return nested;
        }
    }
    compiled_dir.to_path_buf()
}

/// Resolve the vendored headers folder (`bbcpu/src`, `zydis/include`, ...):
/// 1. `env_override` (`UU_RECOMP_VENDOR`) when set,
/// 2. Bundle-relative inside `Uncharted Universal.app/Contents/Resources/recomp/vendor`
///    (from `Contents/MacOS/<exe>`) or `<exe_dir>/vendor`,
/// 3. Compiled-in `compiled_dir` (`UU_RECOMP_VENDOR`).
pub fn resolve_vendor_dir(
    env_override: Option<PathBuf>,
    exe_dir: Option<&Path>,
    compiled_dir: &Path,
) -> PathBuf {
    if let Some(dir) = env_override.filter(|p| !p.as_os_str().is_empty()) {
        return dir;
    }
    if let Some(dir) = exe_dir {
        if let Some(contents) = dir.parent() {
            let bundled = contents.join("Resources/recomp/vendor");
            if bundled.join("bbcpu/src").is_dir() {
                return bundled;
            }
        }
        let sibling = dir.join("vendor");
        if sibling.join("bbcpu/src").is_dir() {
            return sibling;
        }
    }
    compiled_dir.to_path_buf()
}

fn current_exe_dir() -> Option<PathBuf> {
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf))
}

/// The folder holding `uu-scan`, `uu-bbrecomp` and `uu-fuzz-recomp`: `UU_RECOMP_TOOLS` if set,
/// else bundle-relative next to the running binary, else `build.rs`'s `UU_RECOMP_TOOLS_DIR`.
pub fn tools_dir() -> PathBuf {
    let exe_dir = current_exe_dir();
    resolve_tools_dir(
        std::env::var_os("UU_RECOMP_TOOLS").map(PathBuf::from),
        exe_dir.as_deref(),
        Path::new(env!("UU_RECOMP_TOOLS_DIR")),
    )
}

/// The vendored headers: `UU_RECOMP_VENDOR` if set, else bundle-relative inside
/// `Contents/Resources/recomp/vendor`, else `apple/vendor` of the checkout this crate was built from.
pub fn vendor_dir() -> PathBuf {
    let exe_dir = current_exe_dir();
    resolve_vendor_dir(
        std::env::var_os("UU_RECOMP_VENDOR").map(PathBuf::from),
        exe_dir.as_deref(),
        Path::new(env!("UU_RECOMP_VENDOR")),
    )
}

/// The include folders generated C is compiled against: bbcpu's `src` (`recomp/rc.h`) and the
/// Zydis and Zycore headers its `cpu_internal.h` includes.
pub fn include_dirs() -> Vec<PathBuf> {
    let vendor = vendor_dir();
    vec![
        vendor.join("bbcpu/src"),
        vendor.join("zydis/include"),
        vendor.join("zydis/dependencies/zycore/include"),
    ]
}

/// One host tool by name; `Err` names the missing file.
pub fn tool(name: &str) -> Result<PathBuf, String> {
    let path = tools_dir().join(name);
    if path.is_file() {
        Ok(path)
    } else {
        Err(format!(
            "{} is missing: the host tools are built for a macOS host only (cargo build -p uncharted_recomp)",
            path.display()
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_bundle_relative_tools_and_vendor_headers() {
        let root = std::env::temp_dir().join(format!("uu-recomp-bundle-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let macos = root.join("Uncharted Universal.app/Contents/MacOS");
        let vendor = root.join("Uncharted Universal.app/Contents/Resources/recomp/vendor");
        std::fs::create_dir_all(&macos).unwrap();
        std::fs::create_dir_all(vendor.join("bbcpu/src")).unwrap();
        std::fs::write(macos.join("uu-scan"), b"stub").unwrap();

        let compiled = Path::new("/vanished/ci/path");
        assert_eq!(resolve_tools_dir(None, Some(&macos), compiled), macos);
        assert_eq!(resolve_vendor_dir(None, Some(&macos), compiled), vendor);

        let override_dir = PathBuf::from("/explicit/override");
        assert_eq!(
            resolve_tools_dir(Some(override_dir.clone()), Some(&macos), compiled),
            override_dir
        );
        assert_eq!(
            resolve_vendor_dir(Some(override_dir.clone()), Some(&macos), compiled),
            override_dir
        );

        let _ = std::fs::remove_dir_all(&root);
    }
}
