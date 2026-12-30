//! Teaching guide — What it does: Explicit, fail-closed Android Vulkan / Turnip driver-selection config mirroring `android/driver_loader.h` (`#210`)...
//! How it fits: Called by android/apk/src/entry.rs, android/apk/src/lib.rs; coordinates with standard library / OS primitives.
//! What to read next: android/scripts/build_apks.sh and android/driver_loader.h.
//!
//! Explicit, fail-closed Android Vulkan / Turnip driver-selection config mirroring
//! `android/driver_loader.h` (`#210`, Stage 7.03).
//!
//! Custom and bundled Turnip modes require `useLegacyPackaging=true` (`extractNativeLibs="true"`),
//! a driver `.so` inside `app_storage_dir`, and post-load driver identity verification. A silent
//! fallback to the stock Qualcomm Adreno driver is always refused.

use core::ffi::{c_char, c_void};
use std::fmt;

/// Qualcomm Adreno vendor ID (`0x5143`), matching `BB_ANDROID_VENDOR_QUALCOMM`.
pub const VENDOR_ID_QUALCOMM: u32 = 0x5143;
/// ARM Mali vendor ID (`0x13B5`), matching `BB_ANDROID_VENDOR_ARM` (e.g. Google Tensor G2 / Mali-G710).
pub const VENDOR_ID_ARM: u32 = 0x13B5;
/// Samsung Xclipse (RDNA) vendor ID (`0x144D`).
pub const VENDOR_ID_SAMSUNG: u32 = 0x144D;
/// Vulkan 1.3 packed API version (`VK_MAKE_API_VERSION(0, 1, 3, 0)`).
pub const VK_API_VERSION_1_3: u32 = (1 << 22) | (3 << 12);

/// Android GPU memory/swapchain tuning hints ported from ACNH-Universal (`nvn_vk.cpp`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AndroidVulkanTuning {
    /// Recommended upload ring buffer in MiB: 256 MiB for ARM Mali (`0x13B5`, non-mappable dma-buf)
    /// and Samsung Xclipse (`0x144D`), 64 MiB default on Adreno/Turnip.
    pub upload_ring_mb: u32,
    /// Android surfaces rarely expose `B8G8R8A8_UNORM`; prefer `R8G8B8A8_UNORM`.
    pub prefer_rgba8_swapchain: bool,
}

pub const fn android_vulkan_tuning(vendor_id: u32) -> AndroidVulkanTuning {
    let upload_ring_mb = if vendor_id == VENDOR_ID_ARM || vendor_id == VENDOR_ID_SAMSUNG {
        256
    } else {
        64
    };
    AndroidVulkanTuning {
        upload_ring_mb,
        prefer_rgba8_swapchain: true,
    }
}

/// GPU family classification for Android driver selection (`#536`).
#[repr(u32)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AndroidGpuFamily {
    Unknown = 0,
    Adreno = 1,
    Mali = 2,
}

/// Classifies an Android GPU from its Vulkan vendor ID and/or device/driver name (`#536`).
pub fn classify_android_gpu(vendor_id: u32, device_or_driver_name: &str) -> AndroidGpuFamily {
    if vendor_id == VENDOR_ID_QUALCOMM {
        return AndroidGpuFamily::Adreno;
    }
    if vendor_id == VENDOR_ID_ARM {
        return AndroidGpuFamily::Mali;
    }
    if contains_ascii_case_insensitive(device_or_driver_name, "adreno")
        || contains_ascii_case_insensitive(device_or_driver_name, "turnip")
        || contains_ascii_case_insensitive(device_or_driver_name, "freedreno")
    {
        return AndroidGpuFamily::Adreno;
    }
    if contains_ascii_case_insensitive(device_or_driver_name, "mali")
        || contains_ascii_case_insensitive(device_or_driver_name, "immortalis")
        || contains_word_ascii_case_insensitive(device_or_driver_name, "arm")
    {
        return AndroidGpuFamily::Mali;
    }
    AndroidGpuFamily::Unknown
}

/// Android GPU performance tier aligned with `universal-libs` (`crates/android/src/gpu.rs`)
/// and thermal/bandwidth limits for stereoscopic Half-SBS rendering.
#[repr(u32)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AndroidGpuTier {
    /// Low-end or unknown GPUs (e.g. Adreno 5xx/600–629/702–709, Mali-G68/G310/G510, small-core G6xx).
    Low = 0,
    /// Mid-range GPUs (e.g. Adreno 630–699/710–739/800–819, Mali-G710, Mali-G76–G7xx, Xclipse 920).
    Mid = 1,
    /// High-end GPUs eligible for Half-SBS stereo (e.g. Adreno 740+/820+, Immortalis-G715/G720/G925,
    /// Xclipse 940+, Mali-G1-Ultra).
    High = 2,
}

impl AndroidGpuTier {
    /// Only high-end Android GPUs are permitted to enable Half-SBS (`"sbs"`).
    pub const fn allows_half_sbs(self) -> bool {
        matches!(self, Self::High)
    }
}

/// Extracts the Adreno model number from a Vulkan renderer/device name (e.g. `740` for
/// `"Adreno (TM) 740"` or `"Turnip Adreno (TM) 740"`, `830` for `"Adreno 830"`).
/// Compute parts read as one digit (`7` for `"Adreno 7c+ Gen 3"`, `8` for `"Adreno 8cx"`).
/// Returns `0` when no Adreno number is present.
pub fn adreno_model(device_name: &str) -> u32 {
    let Some(at) = find_ascii_case_insensitive(device_name, "adreno") else {
        return 0;
    };
    let rest = device_name[at + "adreno".len()..].trim_start();
    let rest = if rest
        .as_bytes()
        .get(..4)
        .is_some_and(|prefix| prefix.eq_ignore_ascii_case(b"(tm)"))
    {
        rest[4..].trim_start()
    } else {
        rest
    };
    leading_number(rest)
}

/// Extracts the Mali model number and optional core count from a renderer/device name
/// (e.g. `(710, 10)` for `"Mali-G710 MC10"`, `(68, 0)` for `"Mali-G68"`).
/// Returns `(0, 0)` when no `Mali-G` number is present.
pub fn mali_model(device_name: &str) -> (u32, u32) {
    let Some(at) = find_ascii_case_insensitive(device_name, "mali-g") else {
        return (0, 0);
    };
    let rest = &device_name[at + "mali-g".len()..];
    let model = leading_number(rest);
    let digits = rest.bytes().take_while(u8::is_ascii_digit).count();
    if digits == 0 {
        return (0, 0);
    }
    let after = rest[digits..].trim_start();
    let cores = if after
        .as_bytes()
        .get(..2)
        .is_some_and(|prefix| prefix.eq_ignore_ascii_case(b"mc"))
    {
        leading_number(&after[2..])
    } else {
        0
    };
    (model, cores)
}

/// Extracts the Samsung Xclipse model number from a renderer/device name (e.g. `940` for
/// `"Samsung Xclipse 940"`). Returns `0` when no Xclipse number is present.
pub fn xclipse_model(device_name: &str) -> u32 {
    let Some(at) = find_ascii_case_insensitive(device_name, "xclipse") else {
        return 0;
    };
    let rest = device_name[at + "xclipse".len()..].trim_start();
    leading_number(rest)
}

/// Classifies an Android GPU renderer/device string into [`AndroidGpuTier`].
///
/// Mirrors the parsing rules from `universal-libs` (`crates/android/src/gpu.rs`) while gating
/// stereoscopic Half-SBS (`"sbs"`) strictly to flagship silicon (`Adreno 740+/820+`,
/// `Immortalis`, `Xclipse 940+`, `Mali-G1-Ultra`). Unknown strings fail closed to
/// [`AndroidGpuTier::Low`].
pub fn classify_gpu_tier(renderer: &str) -> AndroidGpuTier {
    if contains_ascii_case_insensitive(renderer, "immortalis") {
        return AndroidGpuTier::High;
    }
    if contains_ascii_case_insensitive(renderer, "xclipse") {
        let model = xclipse_model(renderer);
        return if model >= 940 {
            AndroidGpuTier::High
        } else if model >= 900 {
            AndroidGpuTier::Mid
        } else {
            AndroidGpuTier::Low
        };
    }
    // Arm's 2025 Mali-G1: -Ultra is high-end, -Premium and -Pro are mid-range.
    if contains_ascii_case_insensitive(renderer, "mali-g1-")
        || contains_ascii_case_insensitive(renderer, "mali-g1 ")
    {
        return if contains_ascii_case_insensitive(renderer, "ultra") {
            AndroidGpuTier::High
        } else {
            AndroidGpuTier::Mid
        };
    }
    let adreno = adreno_model(renderer);
    if adreno >= 820 || (740..800).contains(&adreno) {
        return AndroidGpuTier::High;
    }
    if (710..740).contains(&adreno)
        || (800..820).contains(&adreno)
        || (630..700).contains(&adreno)
        || (1..100).contains(&adreno)
    {
        return AndroidGpuTier::Mid;
    }
    if adreno > 0 {
        return AndroidGpuTier::Low;
    }
    let (mali, cores) = mali_model(renderer);
    if mali == 310 || mali == 510 || (mali >= 600 && (1..=2).contains(&cores)) {
        AndroidGpuTier::Low
    } else if mali >= 76 {
        AndroidGpuTier::Mid
    } else {
        AndroidGpuTier::Low
    }
}

/// Resolves the effective Android `BB_STEREO_MODE` value from GPU tier, requested mode, and
/// XREAL glasses connection/mode state.
///
/// Full-SBS is disabled on Android (mobile bandwidth/thermal cap):
/// - [`AndroidGpuTier::High`]: `"sbs"`, `"side-by-side"`, and `"full-sbs"` resolve to Half-SBS
///   (`"sbs"`); `"xreal-auto"` resolves to `"sbs"` only when `xreal_connected && xreal_3d`,
///   otherwise `"off"`. All other modes (`"off"`, `""`, `"tb"`, `"anaglyph"`, `"passthrough"`,
///   unknown) resolve to `"off"`.
/// - [`AndroidGpuTier::Mid`] / [`AndroidGpuTier::Low`]: always forced to `"off"`.
pub fn android_stereo_mode(
    tier: AndroidGpuTier,
    requested: &str,
    xreal_connected: bool,
    xreal_3d: bool,
) -> &'static str {
    if !tier.allows_half_sbs() {
        return "off";
    }
    let normalized = requested.trim();
    if normalized.eq_ignore_ascii_case("sbs")
        || normalized.eq_ignore_ascii_case("side-by-side")
        || normalized.eq_ignore_ascii_case("full-sbs")
        || (normalized.eq_ignore_ascii_case("xreal-auto") && xreal_connected && xreal_3d)
    {
        "sbs"
    } else {
        "off"
    }
}

/// Required Vulkan 1.3 / shadPS4 device capabilities for system Tensor/Mali drivers (`#536`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MaliVulkanCaps {
    pub vendor_id: u32,
    pub api_version: u32,
    pub dynamic_rendering: bool,
    pub synchronization2: bool,
    pub timeline_semaphore: bool,
    pub buffer_device_address: bool,
    pub swapchain_extension: bool,
    pub driver_name: String,
}

impl MaliVulkanCaps {
    pub fn validate(&self) -> Result<(), DriverValidationError> {
        if classify_android_gpu(self.vendor_id, &self.driver_name) != AndroidGpuFamily::Mali {
            return Err(DriverValidationError::MaliUnsupportedCapability(
                "Vulkan driver is not ARM/Mali".to_owned(),
            ));
        }
        if self.api_version < VK_API_VERSION_1_3 {
            return Err(DriverValidationError::MaliUnsupportedCapability(
                "Tensor/Mali Vulkan driver requires Vulkan 1.3 or newer".to_owned(),
            ));
        }
        let missing = [
            (!self.dynamic_rendering, "dynamicRendering"),
            (!self.synchronization2, "synchronization2"),
            (!self.timeline_semaphore, "timelineSemaphore"),
            (!self.buffer_device_address, "bufferDeviceAddress"),
            (!self.swapchain_extension, "VK_KHR_swapchain"),
        ]
        .into_iter()
        .find_map(|(is_missing, name)| is_missing.then_some(name));

        if let Some(feature) = missing {
            return Err(DriverValidationError::MaliUnsupportedCapability(format!(
                "Tensor/Mali driver missing required {feature}"
            )));
        }
        Ok(())
    }
}

/// Mirrors `BbAndroidDriverMode` in `android/driver_loader.h`.
#[repr(u32)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DriverMode {
    System = 0,
    Custom = 1,
    Bundled = 2,
}

impl DriverMode {
    pub const fn as_u32(self) -> u32 {
        self as u32
    }

    pub const fn is_custom_or_bundled(self) -> bool {
        matches!(self, Self::Custom | Self::Bundled)
    }
}

impl TryFrom<u32> for DriverMode {
    type Error = DriverValidationError;

    fn try_from(value: u32) -> Result<Self, Self::Error> {
        match value {
            0 => Ok(Self::System),
            1 => Ok(Self::Custom),
            2 => Ok(Self::Bundled),
            other => Err(DriverValidationError::UnknownMode(other)),
        }
    }
}

/// C-ABI mirror of `BbAndroidDriverConfig` in `android/driver_loader.h`.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct CDriverConfig {
    pub mode: u32,
    pub use_legacy_packaging: u32,
    pub native_library_dir: *const c_char,
    pub app_storage_dir: *const c_char,
    pub custom_driver_so: *const c_char,
    pub expected_driver_name: *const c_char,
}

/// Split driver path components passed to `libadrenotools` (`adrenotools_open_libvulkan`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DriverPathParts {
    pub driver_dir: String,
    pub driver_name: String,
    pub tmp_dir: String,
}

/// Safe Rust configuration for Android Vulkan driver bootstrap.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TurnipDriverConfig {
    pub mode: DriverMode,
    pub use_legacy_packaging: bool,
    pub native_library_dir: String,
    pub app_storage_dir: String,
    pub custom_driver_so: String,
    pub expected_driver_name: String,
}

impl TurnipDriverConfig {
    pub fn bundled_turnip(
        native_library_dir: impl Into<String>,
        app_storage_dir: impl Into<String>,
        custom_driver_so: impl Into<String>,
    ) -> Self {
        Self {
            mode: DriverMode::Bundled,
            use_legacy_packaging: true,
            native_library_dir: native_library_dir.into(),
            app_storage_dir: app_storage_dir.into(),
            custom_driver_so: custom_driver_so.into(),
            expected_driver_name: "turnip".to_owned(),
        }
    }

    pub fn custom_turnip(
        native_library_dir: impl Into<String>,
        app_storage_dir: impl Into<String>,
        custom_driver_so: impl Into<String>,
        expected_driver_name: impl Into<String>,
    ) -> Self {
        Self {
            mode: DriverMode::Custom,
            use_legacy_packaging: true,
            native_library_dir: native_library_dir.into(),
            app_storage_dir: app_storage_dir.into(),
            custom_driver_so: custom_driver_so.into(),
            expected_driver_name: expected_driver_name.into(),
        }
    }

    pub fn system_adreno() -> Self {
        Self {
            mode: DriverMode::System,
            use_legacy_packaging: true,
            native_library_dir: String::new(),
            app_storage_dir: String::new(),
            custom_driver_so: String::new(),
            expected_driver_name: String::new(),
        }
    }

    pub fn system_mali() -> Self {
        Self {
            mode: DriverMode::System,
            use_legacy_packaging: true,
            native_library_dir: String::new(),
            app_storage_dir: String::new(),
            custom_driver_so: String::new(),
            expected_driver_name: "mali".to_owned(),
        }
    }

    /// Validates packaging and path preconditions before any driver handle is opened.
    pub fn validate_preconditions(&self) -> Result<Option<DriverPathParts>, DriverValidationError> {
        if !self.mode.is_custom_or_bundled() {
            return Ok(None);
        }
        if !self.use_legacy_packaging {
            return Err(DriverValidationError::LegacyPackagingRequired);
        }
        if self.native_library_dir.is_empty() {
            return Err(DriverValidationError::MissingNativeLibraryDir);
        }
        if self.expected_driver_name.is_empty() {
            return Err(DriverValidationError::MissingExpectedDriverName);
        }
        let (driver_dir, driver_name) =
            split_driver_path(&self.app_storage_dir, &self.custom_driver_so)
                .ok_or(DriverValidationError::InvalidCustomDriverPath)?;
        let storage_trimmed = self.app_storage_dir.trim_end_matches('/');
        let tmp_dir = format!("{storage_trimmed}/adrenotools_tmp");
        Ok(Some(DriverPathParts {
            driver_dir,
            driver_name,
            tmp_dir,
        }))
    }

    /// Verifies the reported Vulkan driver identity, refusing empty names or stock fallback.
    pub fn verify_reported_driver(&self, reported_name: &str) -> Result<(), DriverValidationError> {
        self.verify_reported_driver_with_caps(reported_name, None)
    }

    /// Verifies the reported Vulkan driver identity, optionally using probed system Vulkan caps
    /// (for ARM/Mali/Immortalis/`0x13B5` system drivers, matching `android/driver_loader.cpp` `#683`).
    pub fn verify_reported_driver_with_caps(
        &self,
        reported_name: &str,
        caps: Option<&MaliVulkanCaps>,
    ) -> Result<(), DriverValidationError> {
        let reported = reported_name.trim();
        if reported.is_empty() {
            return Err(DriverValidationError::EmptyReportedDriver);
        }
        if self.mode.is_custom_or_bundled() {
            let expected = self.expected_driver_name.as_str();
            if expected.is_empty() || !contains_ascii_case_insensitive(reported, expected) {
                return Err(DriverValidationError::DriverIdentityMismatch {
                    expected: expected.to_owned(),
                    reported: reported.to_owned(),
                });
            }
        } else if !self.expected_driver_name.is_empty() {
            let expect_mali =
                classify_android_gpu(0, &self.expected_driver_name) == AndroidGpuFamily::Mali;
            if expect_mali {
                let vendor_id = caps.map_or(0, |c| c.vendor_id);
                let caps_name = caps
                    .filter(|c| !c.driver_name.is_empty())
                    .map_or(reported, |c| c.driver_name.as_str());
                let reported_is_adreno =
                    classify_android_gpu(0, reported) == AndroidGpuFamily::Adreno;
                let is_mali = !reported_is_adreno
                    && (classify_android_gpu(vendor_id, reported) == AndroidGpuFamily::Mali
                        || caps.is_some_and(|c| {
                            classify_android_gpu(c.vendor_id, caps_name) == AndroidGpuFamily::Mali
                        }));
                if !is_mali {
                    return Err(DriverValidationError::DriverIdentityMismatch {
                        expected: self.expected_driver_name.clone(),
                        reported: reported.to_owned(),
                    });
                }
            } else if !contains_ascii_case_insensitive(reported, &self.expected_driver_name) {
                return Err(DriverValidationError::DriverIdentityMismatch {
                    expected: self.expected_driver_name.clone(),
                    reported: reported.to_owned(),
                });
            }
        }
        Ok(())
    }
}

/// Errors returned by [`TurnipDriverConfig`] and [`open_validated_driver`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum DriverValidationError {
    UnknownMode(u32),
    LegacyPackagingRequired,
    MissingNativeLibraryDir,
    MissingExpectedDriverName,
    InvalidCustomDriverPath,
    OpenFailed(String),
    EmptyReportedDriver,
    DriverIdentityMismatch { expected: String, reported: String },
    TurnipRequiredForAdreno,
    UnsupportedGpuVendor { vendor_id: u32, name: String },
    MaliUnsupportedCapability(String),
}

impl fmt::Display for DriverValidationError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnknownMode(mode) => write!(f, "unknown Android Vulkan driver mode: {mode}"),
            Self::LegacyPackagingRequired => {
                write!(f, "custom/bundled driver requires useLegacyPackaging=true")
            }
            Self::MissingNativeLibraryDir => {
                write!(f, "nativeLibraryDir is required for custom/bundled driver")
            }
            Self::MissingExpectedDriverName => {
                write!(
                    f,
                    "expected_driver_name is required for custom/bundled driver"
                )
            }
            Self::InvalidCustomDriverPath => {
                write!(f, "custom driver path must reside inside app_storage_dir")
            }
            Self::OpenFailed(reason) => write!(f, "failed to open Vulkan driver: {reason}"),
            Self::EmptyReportedDriver => {
                write!(f, "failed to validate Vulkan driver identity before startup")
            }
            Self::DriverIdentityMismatch { expected, reported } => write!(
                f,
                "selected custom driver identity mismatch (expected '{expected}', got '{reported}'; refusing silent stock fallback)"
            ),
            Self::TurnipRequiredForAdreno => write!(
                f,
                "Snapdragon/Adreno requires bundled or custom Turnip (refusing stock fallback)"
            ),
            Self::UnsupportedGpuVendor { vendor_id, name } => write!(
                f,
                "unsupported Android GPU vendor 0x{vendor_id:04x} ('{name}'); expected Snapdragon/Adreno or Tensor/Mali"
            ),
            Self::MaliUnsupportedCapability(reason) => write!(f, "{reason}"),
        }
    }
}

impl std::error::Error for DriverValidationError {}

/// Selects the explicit driver configuration for the detected Android GPU (`#536`):
/// - Snapdragon / Adreno (`0x5143`): requires a bundled/custom Turnip config (never falls back).
/// - Google Tensor / Mali (`0x13B5`): selects `system_mali()` (`libvulkan.so`) for cap validation.
/// - Unknown GPU: fails closed.
pub fn select_driver_for_gpu(
    vendor_id: u32,
    device_or_driver_name: &str,
    turnip_cfg: Option<&TurnipDriverConfig>,
) -> Result<TurnipDriverConfig, DriverValidationError> {
    match classify_android_gpu(vendor_id, device_or_driver_name) {
        AndroidGpuFamily::Adreno => match turnip_cfg {
            Some(cfg) if cfg.mode.is_custom_or_bundled() => Ok(cfg.clone()),
            _ => Err(DriverValidationError::TurnipRequiredForAdreno),
        },
        AndroidGpuFamily::Mali => Ok(TurnipDriverConfig::system_mali()),
        AndroidGpuFamily::Unknown => Err(DriverValidationError::UnsupportedGpuVendor {
            vendor_id,
            name: device_or_driver_name.to_owned(),
        }),
    }
}

/// Injectable probe mirroring `BbAndroidDriverProbe` for deterministic host tests.
pub trait DriverLoaderProbe {
    type Handle;

    fn open_system(&mut self, so_name: &str) -> Result<Self::Handle, String>;
    fn open_custom(
        &mut self,
        native_library_dir: &str,
        parts: &DriverPathParts,
    ) -> Result<Self::Handle, String>;
    fn query_driver_name(&mut self, handle: &Self::Handle) -> Result<String, String>;
    fn close_handle(&mut self, handle: Self::Handle);

    /// Optional Vulkan 1.3 capability probe for system Tensor/Mali drivers (`#536`).
    fn query_mali_caps(
        &mut self,
        _handle: &Self::Handle,
    ) -> Option<Result<MaliVulkanCaps, String>> {
        None
    }
}

/// Validated open driver handle returned by [`open_validated_driver`].
#[derive(Debug, PartialEq, Eq)]
pub struct ValidatedDriver<H> {
    pub mode: DriverMode,
    pub reported_name: String,
    pub handle: H,
}

/// Executes the strict fail-closed Android driver selection flow:
/// 1. Validates mode, packaging, and path boundaries before touching `dlopen`/`libadrenotools`.
/// 2. Opens only the explicitly requested driver (system vs custom/bundled).
/// 3. Queries the loaded driver name and closes + fails if empty or mismatched.
pub fn open_validated_driver<P: DriverLoaderProbe>(
    cfg: &TurnipDriverConfig,
    probe: &mut P,
) -> Result<ValidatedDriver<P::Handle>, DriverValidationError> {
    let custom_parts = cfg.validate_preconditions()?;
    let handle = match custom_parts {
        None => probe
            .open_system("libvulkan.so")
            .map_err(DriverValidationError::OpenFailed)?,
        Some(ref parts) => probe
            .open_custom(&cfg.native_library_dir, parts)
            .map_err(DriverValidationError::OpenFailed)?,
    };

    let reported = match probe.query_driver_name(&handle) {
        Ok(name) => name,
        Err(_) => {
            probe.close_handle(handle);
            return Err(DriverValidationError::EmptyReportedDriver);
        }
    };

    if reported.trim().is_empty() {
        probe.close_handle(handle);
        return Err(DriverValidationError::EmptyReportedDriver);
    }

    if cfg.mode != DriverMode::System {
        if let Err(err) = cfg.verify_reported_driver(&reported) {
            probe.close_handle(handle);
            return Err(err);
        }
    } else {
        let caps = match probe.query_mali_caps(&handle) {
            Some(Ok(caps)) => Some(caps),
            Some(Err(reason)) => {
                probe.close_handle(handle);
                return Err(DriverValidationError::MaliUnsupportedCapability(reason));
            }
            None => None,
        };

        if let Err(err) = cfg.verify_reported_driver_with_caps(&reported, caps.as_ref()) {
            probe.close_handle(handle);
            return Err(err);
        }

        if let Some(ref caps) = caps {
            let caps_name = if caps.driver_name.is_empty() {
                reported.as_str()
            } else {
                caps.driver_name.as_str()
            };
            let family = classify_android_gpu(caps.vendor_id, caps_name);
            if family == AndroidGpuFamily::Mali {
                if let Err(err) = caps.validate() {
                    probe.close_handle(handle);
                    return Err(err);
                }
            } else if family == AndroidGpuFamily::Adreno && !cfg.expected_driver_name.is_empty() {
                probe.close_handle(handle);
                return Err(DriverValidationError::TurnipRequiredForAdreno);
            }
        }
    }

    Ok(ValidatedDriver {
        mode: cfg.mode,
        reported_name: reported.trim().to_owned(),
        handle,
    })
}

/// Helper linking [`CDriverConfig`] layout check in tests and future FFI wiring.
#[allow(dead_code)]
fn _assert_c_driver_config_non_null_mode(cfg: &CDriverConfig) -> Result<DriverMode, u32> {
    DriverMode::try_from(cfg.mode).map_err(|_| cfg.mode)
}

/// Placeholder for future `dlopen`/`libadrenotools` pointer bridging.
#[allow(dead_code)]
pub type OpaqueDriverHandle = *mut c_void;

fn has_parent_dir_segment(path: &str) -> bool {
    path.split('/').any(|seg| seg == "..")
}

fn split_driver_path(app_storage_dir: &str, custom_driver_so: &str) -> Option<(String, String)> {
    if app_storage_dir.is_empty() || custom_driver_so.is_empty() {
        return None;
    }
    let storage_prefix = app_storage_dir.trim_end_matches('/');
    if storage_prefix.is_empty() {
        return None;
    }
    if has_parent_dir_segment(custom_driver_so) {
        return None;
    }
    let rest = custom_driver_so.strip_prefix(storage_prefix)?;
    if !rest.starts_with('/') {
        return None;
    }
    let slash = custom_driver_so.rfind('/')?;
    if slash + 1 >= custom_driver_so.len() {
        return None;
    }
    let name = &custom_driver_so[slash + 1..];
    if name.is_empty() || name == "." || name == ".." {
        return None;
    }
    let dir = custom_driver_so[..=slash].to_owned();
    Some((dir, name.to_owned()))
}

fn leading_number(s: &str) -> u32 {
    s.bytes().take_while(u8::is_ascii_digit).fold(0u32, |n, b| {
        n.saturating_mul(10).saturating_add(u32::from(b - b'0'))
    })
}

fn find_ascii_case_insensitive(haystack: &str, needle: &str) -> Option<usize> {
    if haystack.is_empty() || needle.is_empty() {
        return None;
    }
    let h = haystack.as_bytes();
    let n = needle.as_bytes();
    h.windows(n.len())
        .position(|window| window.eq_ignore_ascii_case(n))
}

fn contains_ascii_case_insensitive(haystack: &str, needle: &str) -> bool {
    find_ascii_case_insensitive(haystack, needle).is_some()
}

fn contains_word_ascii_case_insensitive(haystack: &str, needle: &str) -> bool {
    if haystack.is_empty() || needle.is_empty() {
        return false;
    }
    let h = haystack.as_bytes();
    let n = needle.as_bytes();
    if n.len() > h.len() {
        return false;
    }
    for i in 0..=h.len() - n.len() {
        let left_ok = i == 0 || !h[i - 1].is_ascii_alphabetic();
        let right_ok = i + n.len() == h.len() || !h[i + n.len()].is_ascii_alphabetic();
        if left_ok && right_ok && h[i..i + n.len()].eq_ignore_ascii_case(n) {
            return true;
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Default)]
    struct MockProbe {
        allow_system: bool,
        allow_custom: bool,
        reported_driver: Option<String>,
        mali_caps: Option<Result<MaliVulkanCaps, String>>,
        open_system_calls: usize,
        open_custom_calls: usize,
        close_calls: usize,
        last_parts: Option<DriverPathParts>,
    }

    impl MockProbe {
        fn turnip_ok() -> Self {
            Self {
                allow_system: true,
                allow_custom: true,
                reported_driver: Some("turnip Mesa 26.2.5".to_owned()),
                ..Self::default()
            }
        }
    }

    impl DriverLoaderProbe for MockProbe {
        type Handle = u64;

        fn open_system(&mut self, _so_name: &str) -> Result<Self::Handle, String> {
            self.open_system_calls += 1;
            if self.allow_system {
                Ok(1)
            } else {
                Err("libvulkan.so failed".to_owned())
            }
        }

        fn open_custom(
            &mut self,
            _native_library_dir: &str,
            parts: &DriverPathParts,
        ) -> Result<Self::Handle, String> {
            self.open_custom_calls += 1;
            self.last_parts = Some(parts.clone());
            if self.allow_custom {
                Ok(2)
            } else {
                Err("libadrenotools failed".to_owned())
            }
        }

        fn query_driver_name(&mut self, _handle: &Self::Handle) -> Result<String, String> {
            self.reported_driver
                .clone()
                .ok_or_else(|| "query failed".to_owned())
        }

        fn close_handle(&mut self, _handle: Self::Handle) {
            self.close_calls += 1;
        }

        fn query_mali_caps(
            &mut self,
            _handle: &Self::Handle,
        ) -> Option<Result<MaliVulkanCaps, String>> {
            self.mali_caps.clone()
        }
    }

    #[test]
    fn driver_mode_discriminants_match_c_header() {
        assert_eq!(DriverMode::System.as_u32(), 0);
        assert_eq!(DriverMode::Custom.as_u32(), 1);
        assert_eq!(DriverMode::Bundled.as_u32(), 2);
        assert_eq!(DriverMode::try_from(0), Ok(DriverMode::System));
        assert_eq!(DriverMode::try_from(1), Ok(DriverMode::Custom));
        assert_eq!(DriverMode::try_from(2), Ok(DriverMode::Bundled));
        assert_eq!(
            DriverMode::try_from(99),
            Err(DriverValidationError::UnknownMode(99))
        );
    }

    #[test]
    fn bundled_and_custom_turnip_validate_paths_and_succeed() {
        let cfg = TurnipDriverConfig::bundled_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u1/files",
            "/data/user/0/org.uncharted.universal.u1/files/drivers/libvulkan_freedreno.so",
        );
        let mut probe = MockProbe::turnip_ok();
        let opened = open_validated_driver(&cfg, &mut probe).expect("bundled turnip should pass");
        assert_eq!(opened.mode, DriverMode::Bundled);
        assert_eq!(opened.handle, 2);
        assert_eq!(opened.reported_name, "turnip Mesa 26.2.5");
        assert_eq!(probe.open_custom_calls, 1);
        assert_eq!(probe.open_system_calls, 0);
        assert_eq!(
            probe.last_parts,
            Some(DriverPathParts {
                driver_dir: "/data/user/0/org.uncharted.universal.u1/files/drivers/".to_owned(),
                driver_name: "libvulkan_freedreno.so".to_owned(),
                tmp_dir: "/data/user/0/org.uncharted.universal.u1/files/adrenotools_tmp".to_owned(),
            })
        );

        let custom = TurnipDriverConfig::custom_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u1/files/",
            "/data/user/0/org.uncharted.universal.u1/files/drivers/libvulkan_freedreno.so",
            "TURNIP",
        );
        let mut probe2 = MockProbe::turnip_ok();
        assert!(open_validated_driver(&custom, &mut probe2).is_ok());
    }

    #[test]
    fn custom_turnip_fails_closed_on_stock_adreno_fallback() {
        let cfg = TurnipDriverConfig::custom_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u2/files",
            "/data/user/0/org.uncharted.universal.u2/files/drivers/libvulkan_freedreno.so",
            "turnip",
        );
        let mut probe = MockProbe {
            allow_system: true,
            allow_custom: true,
            reported_driver: Some("Qualcomm Adreno Vulkan".to_owned()),
            ..MockProbe::default()
        };
        let err = open_validated_driver(&cfg, &mut probe).unwrap_err();
        assert_eq!(
            err,
            DriverValidationError::DriverIdentityMismatch {
                expected: "turnip".to_owned(),
                reported: "Qualcomm Adreno Vulkan".to_owned(),
            }
        );
        assert_eq!(probe.close_calls, 1);
        assert_eq!(probe.open_system_calls, 0);
    }

    #[test]
    fn custom_mode_rejects_bad_packaging_and_escaped_paths_before_opening() {
        let mut no_legacy = TurnipDriverConfig::bundled_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u3/files",
            "/data/user/0/org.uncharted.universal.u3/files/drivers/libvulkan_freedreno.so",
        );
        no_legacy.use_legacy_packaging = false;
        let mut probe = MockProbe::turnip_ok();
        assert_eq!(
            open_validated_driver(&no_legacy, &mut probe).unwrap_err(),
            DriverValidationError::LegacyPackagingRequired
        );
        assert_eq!(probe.open_custom_calls, 0);

        for bad_so in [
            "/data/user/0/org.uncharted.universal.u3/files_evil/libvulkan_freedreno.so",
            "/data/user/0/org.uncharted.universal.u3/files/../libvulkan_freedreno.so",
            "/data/local/tmp/libvulkan_freedreno.so",
            "",
        ] {
            let cfg = TurnipDriverConfig::bundled_turnip(
                "/data/app/lib/arm64",
                "/data/user/0/org.uncharted.universal.u3/files",
                bad_so,
            );
            assert_eq!(
                open_validated_driver(&cfg, &mut probe).unwrap_err(),
                DriverValidationError::InvalidCustomDriverPath
            );
        }
        assert_eq!(probe.open_custom_calls, 0);
    }

    #[test]
    fn explicit_system_mode_still_requires_non_empty_driver_identity() {
        let sys = TurnipDriverConfig::system_adreno();
        let mut ok_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Qualcomm Adreno Vulkan".to_owned()),
            ..MockProbe::default()
        };
        let opened = open_validated_driver(&sys, &mut ok_probe).expect("system adreno ok");
        assert_eq!(opened.mode, DriverMode::System);
        assert_eq!(opened.handle, 1);

        let mut empty_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("   ".to_owned()),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&sys, &mut empty_probe).unwrap_err(),
            DriverValidationError::EmptyReportedDriver
        );
        assert_eq!(empty_probe.close_calls, 1);
    }

    fn valid_mali_g710_caps() -> MaliVulkanCaps {
        MaliVulkanCaps {
            vendor_id: VENDOR_ID_ARM,
            api_version: VK_API_VERSION_1_3,
            dynamic_rendering: true,
            synchronization2: true,
            timeline_semaphore: true,
            buffer_device_address: true,
            swapchain_extension: true,
            driver_name: "Mali-G710".to_owned(),
        }
    }

    #[test]
    fn gpu_classification_and_driver_selection_cover_adreno_and_tensor_mali() {
        assert_eq!(
            classify_android_gpu(VENDOR_ID_QUALCOMM, "Adreno 750"),
            AndroidGpuFamily::Adreno
        );
        assert_eq!(
            classify_android_gpu(VENDOR_ID_ARM, "Mali-G710"),
            AndroidGpuFamily::Mali
        );
        assert_eq!(
            classify_android_gpu(0, "Mali-G710 r0p0"),
            AndroidGpuFamily::Mali
        );
        assert_eq!(
            classify_android_gpu(0x10de, "NVIDIA"),
            AndroidGpuFamily::Unknown
        );

        let turnip = TurnipDriverConfig::bundled_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u1/files",
            "/data/user/0/org.uncharted.universal.u1/files/drivers/libvulkan_freedreno.so",
        );
        assert_eq!(
            select_driver_for_gpu(VENDOR_ID_QUALCOMM, "Adreno 750", Some(&turnip)),
            Ok(turnip.clone())
        );
        assert_eq!(
            select_driver_for_gpu(
                VENDOR_ID_QUALCOMM,
                "Adreno 750",
                Some(&TurnipDriverConfig::system_adreno())
            ),
            Err(DriverValidationError::TurnipRequiredForAdreno)
        );
        assert_eq!(
            select_driver_for_gpu(VENDOR_ID_QUALCOMM, "Adreno 750", None),
            Err(DriverValidationError::TurnipRequiredForAdreno)
        );
        assert_eq!(
            select_driver_for_gpu(VENDOR_ID_ARM, "Mali-G710", None),
            Ok(TurnipDriverConfig::system_mali())
        );
        assert_eq!(
            select_driver_for_gpu(0x9999, "UnknownGPU", Some(&turnip)),
            Err(DriverValidationError::UnsupportedGpuVendor {
                vendor_id: 0x9999,
                name: "UnknownGPU".to_owned(),
            })
        );
    }

    #[test]
    fn tensor_mali_validates_vulkan_13_caps_and_fails_closed_when_missing() {
        let mali_cfg = TurnipDriverConfig::system_mali();
        let mut ok_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Mali-G710".to_owned()),
            mali_caps: Some(Ok(valid_mali_g710_caps())),
            ..MockProbe::default()
        };
        let opened =
            open_validated_driver(&mali_cfg, &mut ok_probe).expect("Tensor/Mali should pass");
        assert_eq!(opened.mode, DriverMode::System);
        assert_eq!(opened.reported_name, "Mali-G710");
        assert_eq!(ok_probe.open_system_calls, 1);
        assert_eq!(ok_probe.open_custom_calls, 0);

        // Vulkan 1.2 fails closed and closes handle.
        let mut vk12_caps = valid_mali_g710_caps();
        vk12_caps.api_version = (1 << 22) | (2 << 12);
        let mut vk12_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Mali-G710".to_owned()),
            mali_caps: Some(Ok(vk12_caps)),
            ..MockProbe::default()
        };
        assert!(matches!(
            open_validated_driver(&mali_cfg, &mut vk12_probe),
            Err(DriverValidationError::MaliUnsupportedCapability(_))
        ));
        assert_eq!(vk12_probe.close_calls, 1);

        // Missing dynamicRendering fails closed and closes handle.
        let mut no_dyn_caps = valid_mali_g710_caps();
        no_dyn_caps.dynamic_rendering = false;
        let mut no_dyn_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Mali-G710".to_owned()),
            mali_caps: Some(Ok(no_dyn_caps)),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&mali_cfg, &mut no_dyn_probe),
            Err(DriverValidationError::MaliUnsupportedCapability(
                "Tensor/Mali driver missing required dynamicRendering".to_owned()
            ))
        );
        assert_eq!(no_dyn_probe.close_calls, 1);

        // Missing synchronization2, timelineSemaphore, bufferDeviceAddress, swapchain, or non-Mali vendor fail closed.
        for (mut caps, expected_substr) in [
            (
                MaliVulkanCaps {
                    synchronization2: false,
                    ..valid_mali_g710_caps()
                },
                "synchronization2",
            ),
            (
                MaliVulkanCaps {
                    timeline_semaphore: false,
                    ..valid_mali_g710_caps()
                },
                "timelineSemaphore",
            ),
            (
                MaliVulkanCaps {
                    buffer_device_address: false,
                    ..valid_mali_g710_caps()
                },
                "bufferDeviceAddress",
            ),
            (
                MaliVulkanCaps {
                    swapchain_extension: false,
                    ..valid_mali_g710_caps()
                },
                "VK_KHR_swapchain",
            ),
        ] {
            let mut p = MockProbe {
                allow_system: true,
                reported_driver: Some("Mali-G710".to_owned()),
                mali_caps: Some(Ok(caps.clone())),
                ..MockProbe::default()
            };
            let err = open_validated_driver(&mali_cfg, &mut p).unwrap_err();
            assert!(
                matches!(err, DriverValidationError::MaliUnsupportedCapability(ref msg) if msg.contains(expected_substr)),
                "unexpected error for {expected_substr}: {err:?}"
            );
            assert_eq!(p.close_calls, 1);
            caps.vendor_id = VENDOR_ID_QUALCOMM;
            caps.driver_name = "Adreno 750".to_owned();
            assert!(matches!(
                caps.validate(),
                Err(DriverValidationError::MaliUnsupportedCapability(_))
            ));
        }

        // system_mali() fails closed if an Adreno driver is reported.
        let mut adreno_on_mali_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Qualcomm Adreno 750".to_owned()),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&mali_cfg, &mut adreno_on_mali_probe).unwrap_err(),
            DriverValidationError::DriverIdentityMismatch {
                expected: "mali".to_owned(),
                reported: "Qualcomm Adreno 750".to_owned(),
            }
        );
        assert_eq!(adreno_on_mali_probe.close_calls, 1);

        // Immortalis and Freedreno/Turnip string classification.
        assert_eq!(
            classify_android_gpu(0, "Immortalis-G715"),
            AndroidGpuFamily::Mali
        );
        assert_eq!(
            classify_android_gpu(0, "Turnip Adreno 740"),
            AndroidGpuFamily::Adreno
        );

        let mali_tuning = android_vulkan_tuning(VENDOR_ID_ARM);
        assert_eq!(mali_tuning.upload_ring_mb, 256);
        assert!(mali_tuning.prefer_rgba8_swapchain);
        assert_eq!(android_vulkan_tuning(VENDOR_ID_QUALCOMM).upload_ring_mb, 64);
    }

    #[test]
    fn issue_683_strict_storage_boundary_and_dotdot_segments() {
        let mut probe = MockProbe::turnip_ok();

        // Trailing slashes on app_storage_dir are stripped cleanly.
        let trailing = TurnipDriverConfig::bundled_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u1/files///",
            "/data/user/0/org.uncharted.universal.u1/files/drivers/libvulkan_freedreno.so",
        );
        let parts = trailing
            .validate_preconditions()
            .expect("trailing slashes on storage dir should be allowed")
            .expect("custom/bundled returns path parts");
        assert_eq!(
            parts.tmp_dir,
            "/data/user/0/org.uncharted.universal.u1/files/adrenotools_tmp"
        );

        // Filename containing ".." (not a parent directory segment) is allowed.
        let dotdot_filename = TurnipDriverConfig::bundled_turnip(
            "/data/app/lib/arm64",
            "/data/user/0/org.uncharted.universal.u1/files",
            "/data/user/0/org.uncharted.universal.u1/files/drivers/lib..so",
        );
        let opened = open_validated_driver(&dotdot_filename, &mut probe)
            .expect("filename containing '..' should be allowed");
        assert_eq!(opened.handle, 2);
        assert_eq!(
            probe.last_parts.as_ref().map(|p| p.driver_name.as_str()),
            Some("lib..so")
        );

        let before_calls = probe.open_custom_calls;
        // Sibling-prefix escape, empty/root-only storage dirs, and ".." segments are rejected.
        for (storage, driver_so) in [
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files_evil/libvulkan_freedreno.so",
            ),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files",
            ),
            (
                "",
                "/data/user/0/org.uncharted.universal.u1/files/libvulkan.so",
            ),
            ("/", "/libvulkan.so"),
            ("///", "/libvulkan.so"),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files/../libvulkan_freedreno.so",
            ),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files/drivers/../libvulkan_freedreno.so",
            ),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files/..",
            ),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files/.",
            ),
            (
                "/data/user/0/org.uncharted.universal.u1/files",
                "/data/user/0/org.uncharted.universal.u1/files/drivers/",
            ),
        ] {
            let cfg = TurnipDriverConfig::bundled_turnip("/data/app/lib/arm64", storage, driver_so);
            assert_eq!(
                open_validated_driver(&cfg, &mut probe).unwrap_err(),
                DriverValidationError::InvalidCustomDriverPath,
                "expected InvalidCustomDriverPath for storage={storage:?} driver_so={driver_so:?}"
            );
        }
        assert_eq!(probe.open_custom_calls, before_calls);
    }

    #[test]
    fn issue_683_word_boundary_arm_classification_rejects_false_positives() {
        assert_eq!(classify_android_gpu(0, "ARM"), AndroidGpuFamily::Mali);
        assert_eq!(classify_android_gpu(0, "arm"), AndroidGpuFamily::Mali);
        assert_eq!(
            classify_android_gpu(0, "ARM Mali-G710"),
            AndroidGpuFamily::Mali
        );
        assert_eq!(classify_android_gpu(0, "ARM-G715"), AndroidGpuFamily::Mali);
        assert_eq!(
            classify_android_gpu(0, "Immortalis-G715"),
            AndroidGpuFamily::Mali
        );
        assert_eq!(
            classify_android_gpu(VENDOR_ID_ARM, "Vendor Driver"),
            AndroidGpuFamily::Mali
        );

        // Words merely containing "arm" as a substring must NOT classify as Mali.
        for non_arm in ["farm", "alarm", "FarmGPU", "AlarmRender", "armor", "warm"] {
            assert_eq!(
                classify_android_gpu(0, non_arm),
                AndroidGpuFamily::Unknown,
                "{non_arm:?} must not match ARM"
            );
        }
    }

    #[test]
    fn issue_683_system_mali_accepts_arm_immortalis_vendor_id_and_rejects_adreno() {
        let mali_cfg = TurnipDriverConfig::system_mali();

        // ARM driverName without literal "mali" substring succeeds.
        let mut arm_caps = valid_mali_g710_caps();
        arm_caps.driver_name = "ARM".to_owned();
        let mut arm_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("ARM".to_owned()),
            mali_caps: Some(Ok(arm_caps)),
            ..MockProbe::default()
        };
        let opened_arm = open_validated_driver(&mali_cfg, &mut arm_probe)
            .expect("system_mali should accept ARM driverName");
        assert_eq!(opened_arm.reported_name, "ARM");

        // Immortalis-G715 driverName without literal "mali" substring succeeds.
        let mut imm_caps = valid_mali_g710_caps();
        imm_caps.driver_name = "Immortalis-G715".to_owned();
        let mut imm_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Immortalis-G715".to_owned()),
            mali_caps: Some(Ok(imm_caps)),
            ..MockProbe::default()
        };
        let opened_imm = open_validated_driver(&mali_cfg, &mut imm_probe)
            .expect("system_mali should accept Immortalis-G715");
        assert_eq!(opened_imm.reported_name, "Immortalis-G715");

        // Generic driverName backed by ARM vendor ID 0x13B5 succeeds.
        let mut vid_caps = valid_mali_g710_caps();
        vid_caps.vendor_id = VENDOR_ID_ARM;
        vid_caps.driver_name = "Proprietary Vulkan Driver".to_owned();
        let mut vid_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Proprietary Vulkan Driver".to_owned()),
            mali_caps: Some(Ok(vid_caps)),
            ..MockProbe::default()
        };
        let opened_vid = open_validated_driver(&mali_cfg, &mut vid_probe)
            .expect("system_mali should accept 0x13B5 vendor ID");
        assert_eq!(opened_vid.reported_name, "Proprietary Vulkan Driver");

        // Adreno stock fallback is still rejected even if caps report 0x13B5 or Qualcomm.
        let mut adreno_caps = valid_mali_g710_caps();
        adreno_caps.vendor_id = VENDOR_ID_QUALCOMM;
        adreno_caps.driver_name = "Qualcomm Adreno 750".to_owned();
        let mut adreno_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Qualcomm Adreno 750".to_owned()),
            mali_caps: Some(Ok(adreno_caps)),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&mali_cfg, &mut adreno_probe).unwrap_err(),
            DriverValidationError::DriverIdentityMismatch {
                expected: "mali".to_owned(),
                reported: "Qualcomm Adreno 750".to_owned(),
            }
        );
        assert_eq!(adreno_probe.close_calls, 1);

        // Spoofed generic name with Qualcomm vendor ID is rejected under system_mali().
        let mut spoofed_caps = valid_mali_g710_caps();
        spoofed_caps.vendor_id = VENDOR_ID_QUALCOMM;
        spoofed_caps.driver_name = "Adreno 750".to_owned();
        let mut spoofed_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Generic Vulkan".to_owned()),
            mali_caps: Some(Ok(spoofed_caps)),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&mali_cfg, &mut spoofed_probe).unwrap_err(),
            DriverValidationError::DriverIdentityMismatch {
                expected: "mali".to_owned(),
                reported: "Generic Vulkan".to_owned(),
            }
        );
        assert_eq!(spoofed_probe.close_calls, 1);

        // Non-Mali expected_driver_name in system mode still refuses Qualcomm stock fallback.
        let mut sys_expected = TurnipDriverConfig::system_adreno();
        sys_expected.expected_driver_name = "vulkan".to_owned();
        let mut sys_adreno_caps = valid_mali_g710_caps();
        sys_adreno_caps.vendor_id = VENDOR_ID_QUALCOMM;
        sys_adreno_caps.driver_name = "Qualcomm Adreno Vulkan".to_owned();
        let mut sys_adreno_probe = MockProbe {
            allow_system: true,
            reported_driver: Some("Qualcomm Adreno Vulkan".to_owned()),
            mali_caps: Some(Ok(sys_adreno_caps)),
            ..MockProbe::default()
        };
        assert_eq!(
            open_validated_driver(&sys_expected, &mut sys_adreno_probe).unwrap_err(),
            DriverValidationError::TurnipRequiredForAdreno
        );
        assert_eq!(sys_adreno_probe.close_calls, 1);

        // "farm" / "alarm" must not pass system_mali() validation.
        for bogus in ["farm", "alarm"] {
            let mut bogus_probe = MockProbe {
                allow_system: true,
                reported_driver: Some(bogus.to_owned()),
                ..MockProbe::default()
            };
            assert_eq!(
                open_validated_driver(&mali_cfg, &mut bogus_probe).unwrap_err(),
                DriverValidationError::DriverIdentityMismatch {
                    expected: "mali".to_owned(),
                    reported: bogus.to_owned(),
                }
            );
            assert_eq!(bogus_probe.close_calls, 1);
        }
    }

    #[test]
    fn gpu_tier_classification_covers_high_mid_and_low_silicon() {
        for high in [
            "Adreno (TM) 740",
            "Turnip Adreno (TM) 740",
            "Adreno (TM) 750",
            "adreno 830",
            "Adreno 840",
            "Immortalis-G715",
            "Immortalis-G720 MC12",
            "IMMORTALIS-G925",
            "Samsung Xclipse 940",
            "Xclipse 950",
            "Mali-G1-Ultra",
        ] {
            assert_eq!(classify_gpu_tier(high), AndroidGpuTier::High, "{high:?}");
            assert!(classify_gpu_tier(high).allows_half_sbs(), "{high:?}");
        }

        for mid in [
            "Adreno (TM) 650",
            "Adreno (TM) 640",
            "Adreno (TM) 630",
            "Adreno (TM) 710",
            "Adreno (TM) 730",
            "Adreno (TM) 810",
            "Adreno 7c+ Gen 3",
            "Adreno 8cx",
            "Mali-G710",
            "Mali-G710 MC10",
            "Mali-G78",
            "Mali-G76",
            "Mali-G1-Premium",
            "Mali-G1-Pro",
            "Samsung Xclipse 920",
        ] {
            assert_eq!(classify_gpu_tier(mid), AndroidGpuTier::Mid, "{mid:?}");
            assert!(!classify_gpu_tier(mid).allows_half_sbs(), "{mid:?}");
        }

        for low in [
            "Adreno (TM) 619",
            "Adreno (TM) 610",
            "Adreno (TM) 540",
            "Adreno 702",
            "Mali-G68",
            "Mali-G610 MC2",
            "Mali-G310",
            "Mali-G510",
            "Mali-G57",
            "Samsung Xclipse 530",
            "Unknown GPU",
            "",
        ] {
            assert_eq!(classify_gpu_tier(low), AndroidGpuTier::Low, "{low:?}");
            assert!(!classify_gpu_tier(low).allows_half_sbs(), "{low:?}");
        }

        assert_eq!(adreno_model("Adreno™ 740"), 0);
        assert_eq!(mali_model("Mali-G710 MC10"), (710, 10));
        assert_eq!(mali_model("Mali-G68"), (68, 0));
        assert_eq!(xclipse_model("Samsung Xclipse 940"), 940);
    }

    #[test]
    fn android_stereo_mode_gates_half_sbs_to_high_tier_and_caps_full_sbs() {
        // High tier allows Half-SBS and downgrades Full-SBS to Half-SBS.
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "sbs", false, false),
            "sbs"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "side-by-side", false, false),
            "sbs"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "full-sbs", false, false),
            "sbs"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "FULL-SBS", true, true),
            "sbs"
        );

        // XREAL auto follows connected + 3D state on High tier only.
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "xreal-auto", true, true),
            "sbs"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "xreal-auto", true, false),
            "off"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "xreal-auto", false, true),
            "off"
        );
        assert_eq!(
            android_stereo_mode(AndroidGpuTier::High, "xreal-auto", false, false),
            "off"
        );

        // Non-SBS or disabled modes remain off even on High tier.
        for req in [
            "off",
            "",
            "tb",
            "top-bottom",
            "anaglyph",
            "passthrough",
            "bad",
        ] {
            assert_eq!(
                android_stereo_mode(AndroidGpuTier::High, req, true, true),
                "off",
                "req={req:?}"
            );
        }

        // Mid and Low tiers always force stereo off regardless of request or XREAL state.
        for tier in [AndroidGpuTier::Mid, AndroidGpuTier::Low] {
            for req in ["sbs", "side-by-side", "full-sbs", "xreal-auto", "tb"] {
                assert_eq!(
                    android_stereo_mode(tier, req, true, true),
                    "off",
                    "tier={tier:?} req={req:?}"
                );
            }
        }
    }
}
