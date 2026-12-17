//! Teaching guide — What it does: Steam library paths, the library images cut from the player's game folder, and deterministic collection artwork output.
//! How it fits: Called by crates/cli/src/commands.rs, crates/core/src/lib.rs; coordinates with error, games::Game.
//! What to read next: crates/core/src/lib.rs and docs/code-map.md.
//!
//! Steam library paths, the library images cut from the player's game folder, and
//! deterministic collection artwork output. Replaces `steam_artwork`, `cover` and `crop_image`
//! of `launcher/uncharted_art.py`; the SteamGridDB download is dropped (core makes no network
//! calls).
//!
//! The five `collection-artwork` assets are the fixed raster references emitted by the former
//! Pillow generator. Keeping those exact outputs avoids changing the established artwork while
//! packaging no longer needs Python or a network service to produce them.

use crate::error::{Error, Result};
use crate::games::Game;
use image::imageops::{self, FilterType};
use image::{DynamicImage, ImageFormat, RgbImage, Rgba, RgbaImage};
use std::path::{Path, PathBuf};

const COLLECTION_ART: [(&str, &[u8]); 5] = [
    (
        "u1.jpg",
        include_bytes!("../data/collection-artwork/u1.jpg"),
    ),
    (
        "u2.jpg",
        include_bytes!("../data/collection-artwork/u2.jpg"),
    ),
    (
        "u3.jpg",
        include_bytes!("../data/collection-artwork/u3.jpg"),
    ),
    (
        "collection_banner.jpg",
        include_bytes!("../data/collection-artwork/collection_banner.jpg"),
    ),
    (
        "emblem.png",
        include_bytes!("../data/collection-artwork/emblem.png"),
    ),
];

/// The collection emblem: a 256 x 256 PNG, the size `size(Art::Icon)` asks for, so it serves
/// as the Steam shortcut's icon as it is.
pub fn emblem_png() -> &'static [u8] {
    COLLECTION_ART[4].1
}

/// Write the original collection artwork without a runtime Python dependency.
///
/// The fixed output assets preserve the prior generator's composition exactly and make repeated
/// builds byte-for-byte deterministic.
pub fn generate_collection_art(out_dir: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(out_dir)?;
    for (name, bytes) in COLLECTION_ART {
        std::fs::write(out_dir.join(name), bytes)?;
    }
    Ok(())
}

#[cfg(test)]
mod collection_art_tests {
    use super::generate_collection_art;
    use image::GenericImageView;

    #[test]
    fn generates_all_five_artworks_deterministically() {
        let dir = std::env::temp_dir().join(format!("uncharted-art-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        generate_collection_art(&dir).unwrap();
        let first: Vec<_> = [
            "u1.jpg",
            "u2.jpg",
            "u3.jpg",
            "collection_banner.jpg",
            "emblem.png",
        ]
        .map(|name| std::fs::read(dir.join(name)).unwrap())
        .into();
        generate_collection_art(&dir).unwrap();
        let second: Vec<_> = [
            "u1.jpg",
            "u2.jpg",
            "u3.jpg",
            "collection_banner.jpg",
            "emblem.png",
        ]
        .map(|name| std::fs::read(dir.join(name)).unwrap())
        .into();
        assert_eq!(first, second);
        assert_eq!(
            image::open(dir.join("u1.jpg")).unwrap().dimensions(),
            (620, 660)
        );
        assert_eq!(
            image::open(dir.join("u2.jpg")).unwrap().dimensions(),
            (620, 660)
        );
        assert_eq!(
            image::open(dir.join("u3.jpg")).unwrap().dimensions(),
            (620, 660)
        );
        assert_eq!(
            image::open(dir.join("collection_banner.jpg"))
                .unwrap()
                .dimensions(),
            (1920, 540)
        );
        assert_eq!(
            image::open(dir.join("emblem.png")).unwrap().dimensions(),
            (256, 256)
        );
        let mut names: Vec<_> = std::fs::read_dir(&dir)
            .unwrap()
            .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        assert_eq!(
            names,
            [
                "collection_banner.jpg",
                "emblem.png",
                "u1.jpg",
                "u2.jpg",
                "u3.jpg"
            ]
        );
        let emblem = image::open(dir.join("emblem.png")).unwrap().to_rgba8();
        assert_eq!(emblem.dimensions(), (256, 256));
        assert_eq!(emblem.get_pixel(0, 0).0[3], 0);
        let _ = std::fs::remove_dir_all(dir);
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Art {
    /// The portrait capsule in the library grid.
    Grid,
    /// The wide capsule (recent games).
    WideGrid,
    /// The banner across the top of the game's page.
    Hero,
    /// The logo drawn over the hero.
    Logo,
    /// The small icon.
    Icon,
}

/// Every `Art`, in the order above.
pub const ALL: [Art; 5] = [Art::Grid, Art::WideGrid, Art::Hero, Art::Logo, Art::Icon];

/// The file name Steam reads for `art` of the shortcut `app_id` (decimal): Grid `<id>p.png`,
/// WideGrid `<id>.png`, Hero `<id>_hero.png`, Logo `<id>_logo.png`, Icon `<id>_icon.png`.
pub fn file_name(art: Art, app_id: u32) -> String {
    match art {
        Art::Grid => format!("{app_id}p.png"),
        Art::WideGrid => format!("{app_id}.png"),
        Art::Hero => format!("{app_id}_hero.png"),
        Art::Logo => format!("{app_id}_logo.png"),
        Art::Icon => format!("{app_id}_icon.png"),
    }
}

/// The size in pixels (width, height) we make `art` at: Grid 600x900, WideGrid 920x430,
/// Hero 1920x620, Logo 1280x720, Icon 256x256.
pub fn size(art: Art) -> (u32, u32) {
    match art {
        Art::Grid => (600, 900),
        Art::WideGrid => (920, 430),
        Art::Hero => (1920, 620),
        Art::Logo => (1280, 720),
        Art::Icon => (256, 256),
    }
}

/// The grid folder of one Steam user folder (`userdata/<id>`): `<user_dir>/config/grid`.
pub fn grid_dir(user_dir: &Path) -> PathBuf {
    user_dir.join("config").join("grid")
}

/// Every image's full path for `app_id` in `user_dir`, in `ALL` order.
pub fn paths(user_dir: &Path, app_id: u32) -> Vec<(Art, PathBuf)> {
    ALL.into_iter()
        .map(|art| (art, grid_dir(user_dir).join(file_name(art, app_id))))
        .collect()
}

/// The file in a game folder an image is cut from, relative with `/`.
///
/// Decided from a real dump's `sce_sys` (CUSA02320): `icon0.png` is the collection's 512x512
/// box art, the only square picture and the only one with the title on it, so it feeds the
/// grid, the wide grid, the logo and the icon. `pic1.png` (1920x1080, the wide picture) feeds
/// the hero, as in `uncharted_art.py`. `pic0.png` (also 1920x1080, the start screen) feeds
/// nothing: it has the hero's shape and adds no portrait or square picture. The three games
/// share the dump's `sce_sys`, so the source is the same for each.
pub fn source_file(art: Art) -> &'static str {
    match art {
        Art::Hero => "sce_sys/pic1.png",
        Art::Grid | Art::WideGrid | Art::Logo | Art::Icon => "sce_sys/icon0.png",
    }
}

/// Cut and size one image for `game` from its `game_dir` (PNG bytes out, `size(art)`), the
/// framing of `steam_artwork` in `uncharted_art.py`:
///
/// - Grid and WideGrid: the box art whole and centred on a blurred, darkened copy of itself
///   (`_framed`).
/// - Hero: `pic1.png` scaled to cover the banner, centred (`_fill`); without `pic1.png` the
///   framed box art, as the Python did.
/// - Icon: the box art scaled to cover 256x256.
/// - Logo (the Python made none): the box art whole and centred on a transparent canvas, so the
///   hero shows around it.
///
/// A game folder without the source picture is `Ok(None)`: the shortcut then goes without that
/// image. A picture that is not a readable PNG or JPEG counts as missing, as `cover()` treated
/// it. Every game of the collection gets the same images (one shared `sce_sys`).
pub fn render(game_dir: &Path, _game: Game, art: Art) -> Result<Option<Vec<u8>>> {
    let (w, h) = size(art);
    let image = match art {
        Art::Hero => match load(&game_dir.join(source_file(Art::Hero)))? {
            Some(wide) => DynamicImage::ImageRgb8(fill(&wide, w, h)),
            None => match load(&game_dir.join(source_file(Art::Grid)))? {
                Some(box_art) => DynamicImage::ImageRgb8(framed(&box_art, w, h)),
                None => return Ok(None),
            },
        },
        _ => {
            let Some(box_art) = load(&game_dir.join(source_file(art)))? else {
                return Ok(None);
            };
            match art {
                Art::Logo => DynamicImage::ImageRgba8(fit_transparent(&box_art, w, h)),
                Art::Icon => DynamicImage::ImageRgb8(fill(&box_art, w, h)),
                _ => DynamicImage::ImageRgb8(framed(&box_art, w, h)),
            }
        }
    };
    encode(&image).map(Some)
}

/// The artwork editor's saved framing for a picture the player chose (`crop_image` in
/// `uncharted_art.py`): `zoom` 1 to 3 over the size that just covers the image, and the focal
/// point `x`, `y` (0 to 1 across the scaled picture) kept in frame. Values outside are clamped.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Crop {
    pub zoom: f64,
    pub x: f64,
    pub y: f64,
}

impl Default for Crop {
    /// No zoom, centred: what `crop_image` uses for a missing crop.
    fn default() -> Crop {
        Crop {
            zoom: 1.0,
            x: 0.5,
            y: 0.5,
        }
    }
}

/// One image cut from a picture the player chose with "Change image" (PNG or JPEG), framed by
/// `crop` (PNG bytes out, `size(art)`). As in `steam_artwork`, the picture replaces the grid,
/// the wide grid and the hero, each with its own crop; the logo and the icon are `Ok(None)`
/// (the caller keeps the game folder's). An unreadable picture is `Ok(None)` too: the Python
/// then fell back to the game folder's art.
pub fn render_custom(picture: &Path, art: Art, crop: Crop) -> Result<Option<Vec<u8>>> {
    if matches!(art, Art::Logo | Art::Icon) {
        return Ok(None);
    }
    let Some(image) = load(picture)? else {
        return Ok(None);
    };
    let (w, h) = size(art);
    encode(&DynamicImage::ImageRgb8(crop_to(&image, w, h, crop))).map(Some)
}

/// The picture at `path` as RGB, `None` when it is missing or not a readable PNG or JPEG.
fn load(path: &Path) -> Result<Option<RgbImage>> {
    let bytes = match std::fs::read(path) {
        Ok(bytes) => bytes,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(Error::Io(format!("{}: {e}", path.display()))),
    };
    Ok(image::load_from_memory(&bytes).ok().map(|i| i.to_rgb8()))
}

fn encode(image: &DynamicImage) -> Result<Vec<u8>> {
    let mut out = std::io::Cursor::new(Vec::new());
    image
        .write_to(&mut out, ImageFormat::Png)
        .map_err(|e| Error::Io(format!("encoding a Steam image: {e}")))?;
    Ok(out.into_inner())
}

/// `math.ceil(side * scale)`, at least 1.
fn scaled(side: u32, scale: f64) -> u32 {
    ((f64::from(side) * scale).ceil() as u32).max(1)
}

/// `_fill`: scaled to cover `w`x`h` (Lanczos), centred.
fn fill(image: &RgbImage, w: u32, h: u32) -> RgbImage {
    let (iw, ih) = image.dimensions();
    let scale = (f64::from(w) / f64::from(iw)).max(f64::from(h) / f64::from(ih));
    let big = imageops::resize(
        image,
        scaled(iw, scale),
        scaled(ih, scale),
        FilterType::Lanczos3,
    );
    let (bw, bh) = big.dimensions();
    imageops::crop_imm(&big, (bw - w) / 2, (bh - h) / 2, w, h).to_image()
}

/// `_framed`: the square box art centred on a blurred copy of itself, 35% of the way toward
/// (10, 8, 6).
fn framed(art: &RgbImage, w: u32, h: u32) -> RgbImage {
    let radius = w.max(h) as f32 / 30.0;
    let mut background = imageops::fast_blur(&fill(art, w, h), radius);
    let shade = [10.0_f32, 8.0, 6.0];
    for pixel in background.pixels_mut() {
        for (channel, toward) in pixel.0.iter_mut().zip(shade) {
            *channel = (f32::from(*channel) * 0.65 + toward * 0.35) as u8;
        }
    }
    let side = w.min(h);
    let square = imageops::resize(art, side, side, FilterType::Lanczos3);
    imageops::replace(
        &mut background,
        &square,
        i64::from((w - side) / 2),
        i64::from((h - side) / 2),
    );
    background
}

/// The whole picture inside `w`x`h`, centred on a transparent canvas (`_fit` without the
/// background colour).
fn fit_transparent(image: &RgbImage, w: u32, h: u32) -> RgbaImage {
    let (iw, ih) = image.dimensions();
    let scale = (f64::from(w) / f64::from(iw)).min(f64::from(h) / f64::from(ih));
    let side = |s: u32| ((f64::from(s) * scale).round_ties_even() as u32).max(1);
    let small = DynamicImage::ImageRgb8(imageops::resize(
        image,
        side(iw).min(w),
        side(ih).min(h),
        FilterType::Lanczos3,
    ))
    .to_rgba8();
    let mut canvas = RgbaImage::from_pixel(w, h, Rgba([0, 0, 0, 0]));
    let (sw, sh) = small.dimensions();
    imageops::replace(
        &mut canvas,
        &small,
        i64::from((w - sw) / 2),
        i64::from((h - sh) / 2),
    );
    canvas
}

/// `crop_image`: cover `w`x`h` times the zoom, keeping the focal point in frame.
fn crop_to(image: &RgbImage, w: u32, h: u32, crop: Crop) -> RgbImage {
    let zoom = crop.zoom.clamp(1.0, 3.0);
    let (fx, fy) = (crop.x.clamp(0.0, 1.0), crop.y.clamp(0.0, 1.0));
    let (iw, ih) = image.dimensions();
    let scale = (f64::from(w) / f64::from(iw)).max(f64::from(h) / f64::from(ih)) * zoom;
    let big = imageops::resize(
        image,
        scaled(iw, scale),
        scaled(ih, scale),
        FilterType::Lanczos3,
    );
    let (bw, bh) = big.dimensions();
    // Python's round() takes halves to even; then max(0, min(limit, v)).
    let place = |focus: f64, side: u32, out: u32| {
        let v = (focus * f64::from(side) - f64::from(out) / 2.0).round_ties_even();
        v.clamp(0.0, f64::from(side - out)) as u32
    };
    imageops::crop_imm(&big, place(fx, bw, w), place(fy, bh, h), w, h).to_image()
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{GenericImageView, Rgb};

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(name: &str) -> TempDir {
            let dir = std::env::temp_dir()
                .join(format!("uncharted-artwork-{name}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(dir.join("sce_sys")).unwrap();
            TempDir(dir)
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    fn save(path: &Path, image: &RgbImage) {
        image.save_with_format(path, ImageFormat::Png).unwrap();
    }

    /// A game folder with plain-colour stand-ins for the dump's pictures (no game data).
    fn game_folder(name: &str, box_art: bool, wide: bool) -> TempDir {
        let dir = TempDir::new(name);
        if box_art {
            save(
                &dir.0.join("sce_sys/icon0.png"),
                &RgbImage::from_pixel(512, 512, Rgb([220, 20, 30])),
            );
        }
        if wide {
            save(
                &dir.0.join("sce_sys/pic1.png"),
                &RgbImage::from_pixel(1920, 1080, Rgb([20, 40, 220])),
            );
        }
        dir
    }

    fn decode(bytes: &[u8]) -> DynamicImage {
        image::load_from_memory_with_format(bytes, ImageFormat::Png).unwrap()
    }

    #[test]
    fn sources_come_from_the_dump_sce_sys() {
        assert_eq!(source_file(Art::Hero), "sce_sys/pic1.png");
        for art in [Art::Grid, Art::WideGrid, Art::Logo, Art::Icon] {
            assert_eq!(source_file(art), "sce_sys/icon0.png");
        }
    }

    #[test]
    fn every_image_is_made_at_its_steam_size() {
        let dir = game_folder("sizes", true, true);
        for game in Game::ALL {
            for art in ALL {
                let png = render(&dir.0, game, art).unwrap().expect("an image");
                assert_eq!(&png[..8], b"\x89PNG\r\n\x1a\n");
                assert_eq!(decode(&png).dimensions(), size(art), "{art:?}");
            }
        }
    }

    #[test]
    fn framing_follows_steam_artwork() {
        let dir = game_folder("framing", true, true);
        let grid = decode(&render(&dir.0, Game::U1, Art::Grid).unwrap().unwrap()).to_rgb8();
        // The box art fills the middle 600x600; the blurred copy, 35% darker, above and below.
        assert_eq!(grid.get_pixel(300, 450).0, [220, 20, 30]);
        let shaded = |c: f32, toward: f32| (c * 0.65 + toward * 0.35) as u8;
        assert_eq!(
            grid.get_pixel(300, 5).0,
            [shaded(220.0, 10.0), shaded(20.0, 8.0), shaded(30.0, 6.0)]
        );
        let hero = decode(&render(&dir.0, Game::U1, Art::Hero).unwrap().unwrap()).to_rgb8();
        assert_eq!(hero.get_pixel(960, 310).0, [20, 40, 220]);
        let logo = decode(&render(&dir.0, Game::U1, Art::Logo).unwrap().unwrap()).to_rgba8();
        assert_eq!(logo.get_pixel(640, 360).0, [220, 20, 30, 255]);
        assert_eq!(logo.get_pixel(10, 360).0[3], 0);
        let icon = decode(&render(&dir.0, Game::U1, Art::Icon).unwrap().unwrap()).to_rgb8();
        assert_eq!(icon.get_pixel(128, 128).0, [220, 20, 30]);
    }

    #[test]
    fn hero_falls_back_to_the_framed_box_art() {
        let dir = game_folder("hero-fallback", true, false);
        let hero = render(&dir.0, Game::U2, Art::Hero).unwrap().unwrap();
        let hero = decode(&hero).to_rgb8();
        assert_eq!(hero.dimensions(), (1920, 620));
        assert_eq!(hero.get_pixel(960, 310).0, [220, 20, 30]);
        assert_ne!(hero.get_pixel(5, 310).0, [220, 20, 30]);
    }

    #[test]
    fn a_missing_source_picture_gives_none() {
        let empty = game_folder("missing", false, false);
        for art in ALL {
            assert_eq!(render(&empty.0, Game::U3, art).unwrap(), None, "{art:?}");
        }
        let wide_only = game_folder("wide-only", false, true);
        assert!(render(&wide_only.0, Game::U3, Art::Hero).unwrap().is_some());
        assert_eq!(render(&wide_only.0, Game::U3, Art::Grid).unwrap(), None);
    }

    #[test]
    fn a_damaged_picture_counts_as_missing() {
        let dir = game_folder("damaged", false, false);
        std::fs::write(dir.0.join("sce_sys/icon0.png"), b"not a png").unwrap();
        assert_eq!(render(&dir.0, Game::U1, Art::Grid).unwrap(), None);
    }

    // tests/test_uncharted_art.py: test_one_custom_image_creates_all_steam_sizes
    #[test]
    fn one_custom_image_creates_all_steam_sizes() {
        let dir = TempDir::new("custom");
        let picture = dir.0.join("collection.png");
        save(
            &picture,
            &RgbImage::from_pixel(1200, 700, Rgb([30, 180, 90])),
        );
        let made: Vec<_> = ALL
            .into_iter()
            .filter_map(|art| {
                render_custom(&picture, art, Crop::default())
                    .unwrap()
                    .map(|png| (art, decode(&png).dimensions()))
            })
            .collect();
        assert_eq!(
            made,
            [
                (Art::Grid, (600, 900)),
                (Art::WideGrid, (920, 430)),
                (Art::Hero, (1920, 620))
            ]
        );
        assert_eq!(
            render_custom(&dir.0.join("none.png"), Art::Grid, Crop::default()).unwrap(),
            None
        );
    }

    // tests/test_uncharted_art.py: test_crop_settings_keep_independent_focus
    #[test]
    fn crop_settings_keep_independent_focus() {
        let mut source = RgbImage::from_pixel(300, 100, Rgb([220, 20, 30]));
        for x in 200..300 {
            for y in 0..100 {
                source.put_pixel(x, y, Rgb([20, 40, 220]));
            }
        }
        let at = |x: f64| Crop {
            zoom: 1.0,
            x,
            y: 0.5,
        };
        let left = crop_to(&source, 100, 100, at(0.0));
        let right = crop_to(&source, 100, 100, at(1.0));
        assert_eq!(left.get_pixel(50, 50).0, [220, 20, 30]);
        assert_eq!(right.get_pixel(50, 50).0, [20, 40, 220]);
    }

    #[test]
    fn crop_clamps_zoom_and_focus() {
        let mut source = RgbImage::from_pixel(100, 100, Rgb([0, 0, 0]));
        source.put_pixel(99, 99, Rgb([255, 255, 255]));
        let wild = Crop {
            zoom: 9.0,
            x: 4.0,
            y: -2.0,
        };
        let clamped = Crop {
            zoom: 3.0,
            x: 1.0,
            y: 0.0,
        };
        assert_eq!(
            crop_to(&source, 40, 40, wild),
            crop_to(&source, 40, 40, clamped)
        );
        assert_eq!(crop_to(&source, 40, 40, clamped).dimensions(), (40, 40));
        assert_eq!(
            Crop::default(),
            Crop {
                zoom: 1.0,
                x: 0.5,
                y: 0.5
            }
        );
    }

    #[test]
    fn output_is_deterministic() {
        let dir = game_folder("deterministic", true, true);
        for art in ALL {
            assert_eq!(
                render(&dir.0, Game::U1, art).unwrap(),
                render(&dir.0, Game::U1, art).unwrap()
            );
        }
    }
}

// ---------------------------------------------------------------------------
// Setup-time button prompt sheet generator (SPEC.md M16, M9; R3.01, #863, #439)
// ---------------------------------------------------------------------------

/// Subdirectory inside a prepared game install holding setup-generated prompt atlases.
pub const PROMPT_ATLAS_DIR: &str = "prompts";

/// File header magic for setup-generated RGBA8 prompt atlases (`.bbpr`).
pub const PROMPT_ATLAS_MAGIC: [u8; 4] = *b"BBPR";

/// Current `.bbpr` format version.
pub const PROMPT_ATLAS_VERSION: u32 = 1;

/// Standard `ps4_sheet` dimensions (pixels, square) shared by U1, U2, and U3.
pub const PROMPT_SHEET_SIZE: u32 = 512;

/// Controller prompt families generated at setup (PlayStation uses the game's original sheet).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PromptFamily {
    Xbox,
    Nintendo,
    Keyboard,
}

/// Every generated prompt family, in deterministic order.
pub const ALL_PROMPT_FAMILIES: [PromptFamily; 3] = [
    PromptFamily::Xbox,
    PromptFamily::Nintendo,
    PromptFamily::Keyboard,
];

impl PromptFamily {
    /// File name written under [`PROMPT_ATLAS_DIR`].
    pub const fn file_name(self) -> &'static str {
        match self {
            Self::Xbox => "xbox.bbpr",
            Self::Nintendo => "nintendo.bbpr",
            Self::Keyboard => "keyboard.bbpr",
        }
    }

    /// Lower-case family name used in `prompts/manifest.json` and `BB_BUTTON_PROMPTS`.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Xbox => "xbox",
            Self::Nintendo => "nintendo",
            Self::Keyboard => "keyboard",
        }
    }
}

/// Logical icon kind occupying a slot on `ps4_sheet` (matches `button_prompts.cpp`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PromptIcon {
    Cross,
    Circle,
    Square,
    Triangle,
    L1,
    R1,
    L2,
    R2,
    L3,
    R3,
    Options,
    Touchpad,
    Move,
    Look,
    /// D-pad with a 4-bit lit mask: bit 0 = Up, 1 = Down, 2 = Left, 3 = Right.
    DPad(u8),
}

/// One icon rectangle on the 512x512 `ps4_sheet` (exclusive `x1`, `y1`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PromptSlot {
    pub x0: u16,
    pub y0: u16,
    pub x1: u16,
    pub y1: u16,
    pub icon: PromptIcon,
}

const LIT_UP: u8 = 1;
const LIT_DOWN: u8 = 2;
const LIT_LEFT: u8 = 4;
const LIT_RIGHT: u8 = 8;

/// The 29 `ps4_sheet` slots shared across Uncharted 1, 2, and 3 (mirrors `button_prompts.cpp`).
/// SHARE is intentionally omitted so it stays untouched when a dump sheet is supplied.
pub const PS4_SHEET_SLOTS: [PromptSlot; 29] = [
    PromptSlot {
        x0: 5,
        y0: 81,
        x1: 59,
        y1: 134,
        icon: PromptIcon::Circle,
    },
    PromptSlot {
        x0: 69,
        y0: 80,
        x1: 123,
        y1: 134,
        icon: PromptIcon::Square,
    },
    PromptSlot {
        x0: 134,
        y0: 81,
        x1: 187,
        y1: 134,
        icon: PromptIcon::Triangle,
    },
    PromptSlot {
        x0: 197,
        y0: 81,
        x1: 251,
        y1: 134,
        icon: PromptIcon::Cross,
    },
    PromptSlot {
        x0: 7,
        y0: 144,
        x1: 58,
        y1: 194,
        icon: PromptIcon::R2,
    },
    PromptSlot {
        x0: 70,
        y0: 144,
        x1: 121,
        y1: 194,
        icon: PromptIcon::L2,
    },
    PromptSlot {
        x0: 132,
        y0: 148,
        x1: 198,
        y1: 186,
        icon: PromptIcon::Move,
    },
    PromptSlot {
        x0: 153,
        y0: 196,
        x1: 208,
        y1: 239,
        icon: PromptIcon::Options,
    },
    PromptSlot {
        x0: 14,
        y0: 202,
        x1: 61,
        y1: 248,
        icon: PromptIcon::Move,
    },
    PromptSlot {
        x0: 88,
        y0: 202,
        x1: 135,
        y1: 248,
        icon: PromptIcon::Look,
    },
    PromptSlot {
        x0: 7,
        y0: 256,
        x1: 76,
        y1: 300,
        icon: PromptIcon::Touchpad,
    },
    PromptSlot {
        x0: 96,
        y0: 259,
        x1: 150,
        y1: 291,
        icon: PromptIcon::R1,
    },
    PromptSlot {
        x0: 173,
        y0: 250,
        x1: 227,
        y1: 282,
        icon: PromptIcon::L1,
    },
    PromptSlot {
        x0: 15,
        y0: 306,
        x1: 61,
        y1: 351,
        icon: PromptIcon::L3,
    },
    PromptSlot {
        x0: 89,
        y0: 306,
        x1: 135,
        y1: 351,
        icon: PromptIcon::R3,
    },
    PromptSlot {
        x0: 263,
        y0: 5,
        x1: 314,
        y1: 55,
        icon: PromptIcon::R2,
    },
    PromptSlot {
        x0: 326,
        y0: 5,
        x1: 377,
        y1: 55,
        icon: PromptIcon::L2,
    },
    PromptSlot {
        x0: 406,
        y0: 55,
        x1: 466,
        y1: 101,
        icon: PromptIcon::Options,
    },
    PromptSlot {
        x0: 270,
        y0: 63,
        x1: 317,
        y1: 109,
        icon: PromptIcon::Move,
    },
    PromptSlot {
        x0: 344,
        y0: 63,
        x1: 391,
        y1: 109,
        icon: PromptIcon::Look,
    },
    PromptSlot {
        x0: 429,
        y0: 111,
        x1: 483,
        y1: 143,
        icon: PromptIcon::L1,
    },
    PromptSlot {
        x0: 352,
        y0: 120,
        x1: 406,
        y1: 152,
        icon: PromptIcon::R1,
    },
    PromptSlot {
        x0: 271,
        y0: 167,
        x1: 317,
        y1: 212,
        icon: PromptIcon::L3,
    },
    PromptSlot {
        x0: 345,
        y0: 167,
        x1: 391,
        y1: 212,
        icon: PromptIcon::R3,
    },
    PromptSlot {
        x0: 4,
        y0: 3,
        x1: 71,
        y1: 72,
        icon: PromptIcon::DPad(0),
    },
    PromptSlot {
        x0: 79,
        y0: 3,
        x1: 146,
        y1: 72,
        icon: PromptIcon::DPad(LIT_LEFT | LIT_RIGHT),
    },
    PromptSlot {
        x0: 154,
        y0: 3,
        x1: 221,
        y1: 72,
        icon: PromptIcon::DPad(LIT_UP | LIT_DOWN),
    },
    PromptSlot {
        x0: 247,
        y0: 224,
        x1: 315,
        y1: 294,
        icon: PromptIcon::DPad(LIT_UP),
    },
    PromptSlot {
        x0: 4,
        y0: 358,
        x1: 71,
        y1: 427,
        icon: PromptIcon::DPad(LIT_DOWN),
    },
];

/// Candidate relative paths in a dump directory where an unpacked 512x512 icon sheet may live.
const DUMP_ICON_SHEET_CANDIDATES: [&str; 3] = [
    "prompts/ps4_sheet.png",
    "sce_sys/button_prompts.png",
    "sce_sys/icon_sheet.png",
];

/// Look for an unpacked 512x512 RGBA8 icon sheet inside `dump_dir`.
///
/// Returns `Ok(None)` when no unpacked icon sheet PNG exists or its dimensions are not 512x512.
pub fn discover_dump_icon_sheet(dump_dir: &Path) -> Result<Option<RgbaImage>> {
    for rel in DUMP_ICON_SHEET_CANDIDATES {
        let path = dump_dir.join(rel);
        let bytes = match std::fs::read(&path) {
            Ok(bytes) => bytes,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
            Err(e) => return Err(Error::Io(format!("{}: {e}", path.display()))),
        };
        if let Ok(img) = image::load_from_memory(&bytes) {
            let rgba = img.to_rgba8();
            if rgba.dimensions() == (PROMPT_SHEET_SIZE, PROMPT_SHEET_SIZE) {
                return Ok(Some(rgba));
            }
        }
    }
    Ok(None)
}

/// Encode an RGBA8 prompt sheet into the dependency-free `.bbpr` binary format:
/// 16-byte little-endian header (`"BBPR"`, version `1u32`, `width: u32`, `height: u32`)
/// followed by `width * height * 4` RGBA8 bytes.
pub fn encode_bbpr(image: &RgbaImage) -> Vec<u8> {
    let (w, h) = image.dimensions();
    let raw = image.as_raw();
    let mut out = Vec::with_capacity(16 + raw.len());
    out.extend_from_slice(&PROMPT_ATLAS_MAGIC);
    out.extend_from_slice(&PROMPT_ATLAS_VERSION.to_le_bytes());
    out.extend_from_slice(&w.to_le_bytes());
    out.extend_from_slice(&h.to_le_bytes());
    out.extend_from_slice(raw);
    out
}

/// Decode a `.bbpr` prompt atlas, validating magic, version, dimensions, and exact byte length.
pub fn decode_bbpr(bytes: &[u8]) -> Result<RgbaImage> {
    if bytes.len() < 16 {
        return Err(Error::Prepare(
            "prompt atlas is truncated (< 16 bytes)".into(),
        ));
    }
    if bytes[0..4] != PROMPT_ATLAS_MAGIC {
        return Err(Error::Prepare("prompt atlas has invalid magic".into()));
    }
    let version = u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]);
    if version != PROMPT_ATLAS_VERSION {
        return Err(Error::Prepare(format!(
            "unsupported prompt atlas version {version}"
        )));
    }
    let width = u32::from_le_bytes([bytes[8], bytes[9], bytes[10], bytes[11]]);
    let height = u32::from_le_bytes([bytes[12], bytes[13], bytes[14], bytes[15]]);
    if width == 0 || height == 0 || width > 4096 || height > 4096 {
        return Err(Error::Prepare(format!(
            "prompt atlas dimensions {width}x{height} out of range"
        )));
    }
    let expected = usize::try_from(width)
        .ok()
        .and_then(|w| usize::try_from(height).ok().and_then(|h| w.checked_mul(h)))
        .and_then(|px| px.checked_mul(4))
        .and_then(|n| n.checked_add(16))
        .ok_or_else(|| Error::Prepare("prompt atlas size overflow".into()))?;
    if bytes.len() != expected {
        return Err(Error::Prepare(format!(
            "prompt atlas length {} does not match header {}x{} (expected {expected})",
            bytes.len(),
            width,
            height
        )));
    }
    RgbaImage::from_raw(width, height, bytes[16..].to_vec())
        .ok_or_else(|| Error::Prepare("prompt atlas RGBA8 buffer mismatch".into()))
}

/// Render one 512x512 RGBA8 replacement prompt sheet for `family`.
///
/// When `base_sheet` is `Some`, pixels outside [`PS4_SHEET_SLOTS`] (e.g. SHARE) are preserved
/// verbatim from the owner's dump icon sheet while all 29 button slots are redrawn with original
/// procedural glyphs for `family`. When `None`, a transparent 512x512 canvas is used.
pub fn render_prompt_sheet(
    base_sheet: Option<&RgbaImage>,
    family: PromptFamily,
) -> Result<RgbaImage> {
    let mut canvas = match base_sheet {
        Some(sheet) => {
            if sheet.dimensions() != (PROMPT_SHEET_SIZE, PROMPT_SHEET_SIZE) {
                return Err(Error::Prepare(format!(
                    "prompt base sheet must be {PROMPT_SHEET_SIZE}x{PROMPT_SHEET_SIZE}, got {}x{}",
                    sheet.width(),
                    sheet.height()
                )));
            }
            sheet.clone()
        }
        None => RgbaImage::from_pixel(PROMPT_SHEET_SIZE, PROMPT_SHEET_SIZE, Rgba([0, 0, 0, 0])),
    };

    for slot in PS4_SHEET_SLOTS {
        clear_slot(&mut canvas, slot);
        draw_prompt_slot(&mut canvas, slot, family);
    }
    Ok(canvas)
}

/// Generate all three controller-family `.bbpr` prompt atlases and `prompts/manifest.json`
/// under `out_dir/prompts/`. Returns the sorted list of relative paths written.
pub fn generate_prompt_sheets(
    base_sheet: Option<&RgbaImage>,
    out_dir: &Path,
) -> Result<Vec<String>> {
    let prompts_dir = out_dir.join(PROMPT_ATLAS_DIR);
    std::fs::create_dir_all(&prompts_dir)?;

    let mut files = Vec::with_capacity(ALL_PROMPT_FAMILIES.len() + 1);
    for family in ALL_PROMPT_FAMILIES {
        let img = render_prompt_sheet(base_sheet, family)?;
        let encoded = encode_bbpr(&img);
        let rel = format!("{PROMPT_ATLAS_DIR}/{}", family.file_name());
        std::fs::write(out_dir.join(&rel), encoded)?;
        files.push(rel);
    }

    let source = if base_sheet.is_some() {
        "dump"
    } else {
        "synthetic"
    };
    let manifest = serde_json::json!({
        "version": PROMPT_ATLAS_VERSION,
        "width": PROMPT_SHEET_SIZE,
        "height": PROMPT_SHEET_SIZE,
        "slots": PS4_SHEET_SLOTS.len(),
        "source": source,
        "families": {
            "xbox": PromptFamily::Xbox.file_name(),
            "nintendo": PromptFamily::Nintendo.file_name(),
            "keyboard": PromptFamily::Keyboard.file_name(),
        }
    });
    let manifest_rel = format!("{PROMPT_ATLAS_DIR}/manifest.json");
    let manifest_bytes = serde_json::to_vec_pretty(&manifest)
        .map_err(|e| Error::Prepare(format!("encoding prompt manifest: {e}")))?;
    std::fs::write(out_dir.join(&manifest_rel), manifest_bytes)?;
    files.push(manifest_rel);
    files.sort();
    Ok(files)
}

/// Discover an optional unpacked icon sheet in `dump_dir` and generate all setup-time prompt
/// sheets into `install_dir/prompts/`.
pub fn generate_prompt_sheets_for_dump(dump_dir: &Path, install_dir: &Path) -> Result<Vec<String>> {
    let base = discover_dump_icon_sheet(dump_dir)?;
    generate_prompt_sheets(base.as_ref(), install_dir)
}

/// Clear the slot rectangle plus the 3-px outer glow margin extracted by `button_prompts.cpp`
/// so the original PlayStation icon's glow halo never leaks into replacement patches.
const SLOT_GLOW_MARGIN: u32 = 3;

fn clear_slot(canvas: &mut RgbaImage, slot: PromptSlot) {
    let x0 = u32::from(slot.x0)
        .saturating_sub(SLOT_GLOW_MARGIN)
        .min(canvas.width());
    let y0 = u32::from(slot.y0)
        .saturating_sub(SLOT_GLOW_MARGIN)
        .min(canvas.height());
    let x1 = u32::from(slot.x1)
        .saturating_add(SLOT_GLOW_MARGIN)
        .min(canvas.width());
    let y1 = u32::from(slot.y1)
        .saturating_add(SLOT_GLOW_MARGIN)
        .min(canvas.height());
    for y in y0..y1 {
        for x in x0..x1 {
            canvas.put_pixel(x, y, Rgba([0, 0, 0, 0]));
        }
    }
}

fn prompt_label(icon: PromptIcon, family: PromptFamily) -> &'static str {
    match (family, icon) {
        (PromptFamily::Xbox, PromptIcon::Cross) => "A",
        (PromptFamily::Xbox, PromptIcon::Circle) => "B",
        (PromptFamily::Xbox, PromptIcon::Square) => "X",
        (PromptFamily::Xbox, PromptIcon::Triangle) => "Y",
        (PromptFamily::Xbox, PromptIcon::L1) => "LB",
        (PromptFamily::Xbox, PromptIcon::R1) => "RB",
        (PromptFamily::Xbox, PromptIcon::L2) => "LT",
        (PromptFamily::Xbox, PromptIcon::R2) => "RT",
        (PromptFamily::Xbox, PromptIcon::L3) => "LS",
        (PromptFamily::Xbox, PromptIcon::R3) => "RS",
        (PromptFamily::Xbox, PromptIcon::Options) => "MNU",
        (PromptFamily::Xbox, PromptIcon::Touchpad) => "VW",
        (PromptFamily::Xbox, PromptIcon::Move) => "L",
        (PromptFamily::Xbox, PromptIcon::Look) => "R",
        (PromptFamily::Xbox, PromptIcon::DPad(_)) => "DP",

        // Nintendo Switch face buttons follow Nintendo physical positions (A right, B bottom, X top, Y left).
        (PromptFamily::Nintendo, PromptIcon::Cross) => "B",
        (PromptFamily::Nintendo, PromptIcon::Circle) => "A",
        (PromptFamily::Nintendo, PromptIcon::Square) => "Y",
        (PromptFamily::Nintendo, PromptIcon::Triangle) => "X",
        (PromptFamily::Nintendo, PromptIcon::L1) => "L",
        (PromptFamily::Nintendo, PromptIcon::R1) => "R",
        (PromptFamily::Nintendo, PromptIcon::L2) => "ZL",
        (PromptFamily::Nintendo, PromptIcon::R2) => "ZR",
        (PromptFamily::Nintendo, PromptIcon::L3) => "L3",
        (PromptFamily::Nintendo, PromptIcon::R3) => "R3",
        (PromptFamily::Nintendo, PromptIcon::Options) => "+",
        (PromptFamily::Nintendo, PromptIcon::Touchpad) => "-",
        (PromptFamily::Nintendo, PromptIcon::Move) => "L",
        (PromptFamily::Nintendo, PromptIcon::Look) => "R",
        (PromptFamily::Nintendo, PromptIcon::DPad(_)) => "DP",

        (PromptFamily::Keyboard, PromptIcon::Cross) => "SPC",
        (PromptFamily::Keyboard, PromptIcon::Circle) => "C",
        (PromptFamily::Keyboard, PromptIcon::Square) => "F",
        (PromptFamily::Keyboard, PromptIcon::Triangle) => "E",
        (PromptFamily::Keyboard, PromptIcon::L1) => "Q",
        (PromptFamily::Keyboard, PromptIcon::R1) => "G",
        (PromptFamily::Keyboard, PromptIcon::L2) => "RMB",
        (PromptFamily::Keyboard, PromptIcon::R2) => "LMB",
        (PromptFamily::Keyboard, PromptIcon::L3) => "SHF",
        (PromptFamily::Keyboard, PromptIcon::R3) => "V",
        (PromptFamily::Keyboard, PromptIcon::Options) => "ESC",
        (PromptFamily::Keyboard, PromptIcon::Touchpad) => "TAB",
        (PromptFamily::Keyboard, PromptIcon::Move) => "WAD",
        (PromptFamily::Keyboard, PromptIcon::Look) => "MSE",
        (PromptFamily::Keyboard, PromptIcon::DPad(_)) => "ARR",
    }
}

fn prompt_colors(icon: PromptIcon, family: PromptFamily) -> (Rgba<u8>, Rgba<u8>, Rgba<u8>) {
    // Returns (fill, border, text).
    match (family, icon) {
        (PromptFamily::Xbox, PromptIcon::Cross) => (
            Rgba([34, 139, 34, 255]),
            Rgba([220, 255, 220, 255]),
            Rgba([255, 255, 255, 255]),
        ),
        (PromptFamily::Xbox, PromptIcon::Circle) => (
            Rgba([192, 42, 42, 255]),
            Rgba([255, 220, 220, 255]),
            Rgba([255, 255, 255, 255]),
        ),
        (PromptFamily::Xbox, PromptIcon::Square) => (
            Rgba([38, 96, 196, 255]),
            Rgba([220, 235, 255, 255]),
            Rgba([255, 255, 255, 255]),
        ),
        (PromptFamily::Xbox, PromptIcon::Triangle) => (
            Rgba([206, 158, 24, 255]),
            Rgba([255, 245, 200, 255]),
            Rgba([24, 24, 24, 255]),
        ),
        (PromptFamily::Xbox, _) => (
            Rgba([42, 46, 52, 255]),
            Rgba([180, 190, 200, 255]),
            Rgba([245, 245, 245, 255]),
        ),
        (
            PromptFamily::Nintendo,
            PromptIcon::Cross | PromptIcon::Circle | PromptIcon::Square | PromptIcon::Triangle,
        ) => (
            Rgba([48, 48, 54, 255]),
            Rgba([235, 235, 240, 255]),
            Rgba([255, 255, 255, 255]),
        ),
        (PromptFamily::Nintendo, _) => (
            Rgba([32, 34, 40, 255]),
            Rgba([210, 60, 72, 255]),
            Rgba([245, 245, 245, 255]),
        ),
        (PromptFamily::Keyboard, _) => (
            Rgba([232, 228, 220, 255]),
            Rgba([72, 72, 76, 255]),
            Rgba([24, 24, 28, 255]),
        ),
    }
}

fn draw_prompt_slot(canvas: &mut RgbaImage, slot: PromptSlot, family: PromptFamily) {
    let x0 = u32::from(slot.x0);
    let y0 = u32::from(slot.y0);
    let x1 = u32::from(slot.x1).min(canvas.width());
    let y1 = u32::from(slot.y1).min(canvas.height());
    if x1 <= x0 + 4 || y1 <= y0 + 4 {
        return;
    }

    if let PromptIcon::DPad(lit) = slot.icon {
        draw_dpad_glyph(canvas, x0, y0, x1, y1, lit, family);
        return;
    }

    let (fill, border, fg) = prompt_colors(slot.icon, family);
    let is_face = matches!(
        slot.icon,
        PromptIcon::Cross | PromptIcon::Circle | PromptIcon::Square | PromptIcon::Triangle
    );
    let w = (x1 - x0) as f32;
    let h = (y1 - y0) as f32;
    let cx = x0 as f32 + w * 0.5;
    let cy = y0 as f32 + h * 0.5;

    if is_face && family != PromptFamily::Keyboard {
        let r = w.min(h) * 0.44;
        let inner = (r - 2.2).max(1.0);
        for y in y0..y1 {
            for x in x0..x1 {
                let dx = x as f32 + 0.5 - cx;
                let dy = y as f32 + 0.5 - cy;
                let d = (dx * dx + dy * dy).sqrt();
                if d <= inner {
                    canvas.put_pixel(x, y, fill);
                } else if d <= r {
                    canvas.put_pixel(x, y, border);
                }
            }
        }
    } else {
        let pad = 2u32;
        let bx0 = x0 + pad;
        let by0 = y0 + pad;
        let bx1 = x1 - pad;
        let by1 = y1 - pad;
        for y in by0..by1 {
            for x in bx0..bx1 {
                let on_edge = x < bx0 + 2 || x + 2 >= bx1 || y < by0 + 2 || y + 2 >= by1;
                canvas.put_pixel(x, y, if on_edge { border } else { fill });
            }
        }
    }

    let label = prompt_label(slot.icon, family);
    draw_bitmap_label(canvas, x0, y0, x1, y1, label, fg);
}

fn draw_dpad_glyph(
    canvas: &mut RgbaImage,
    x0: u32,
    y0: u32,
    x1: u32,
    y1: u32,
    lit: u8,
    family: PromptFamily,
) {
    let w = x1 - x0;
    let h = y1 - y0;
    let arm_w = (w / 3).max(6);
    let arm_h = (h / 3).max(6);
    let cx0 = x0 + (w - arm_w) / 2;
    let cy0 = y0 + (h - arm_h) / 2;

    let base = match family {
        PromptFamily::Keyboard => Rgba([220, 216, 208, 255]),
        PromptFamily::Nintendo => Rgba([44, 44, 52, 255]),
        PromptFamily::Xbox => Rgba([52, 56, 62, 255]),
    };
    let highlight = Rgba([244, 168, 42, 255]);

    let fill_rect = |img: &mut RgbaImage, rx0: u32, ry0: u32, rx1: u32, ry1: u32, col: Rgba<u8>| {
        for y in ry0..ry1.min(img.height()) {
            for x in rx0..rx1.min(img.width()) {
                img.put_pixel(x, y, col);
            }
        }
    };

    // Center + four arms, lighting whichever directions `lit` specifies.
    fill_rect(canvas, cx0, cy0, cx0 + arm_w, cy0 + arm_h, base);
    fill_rect(
        canvas,
        cx0,
        y0 + 3,
        cx0 + arm_w,
        cy0,
        if lit & LIT_UP != 0 { highlight } else { base },
    );
    fill_rect(
        canvas,
        cx0,
        cy0 + arm_h,
        cx0 + arm_w,
        y1 - 3,
        if lit & LIT_DOWN != 0 { highlight } else { base },
    );
    fill_rect(
        canvas,
        x0 + 3,
        cy0,
        cx0,
        cy0 + arm_h,
        if lit & LIT_LEFT != 0 { highlight } else { base },
    );
    fill_rect(
        canvas,
        cx0 + arm_w,
        cy0,
        x1 - 3,
        cy0 + arm_h,
        if lit & LIT_RIGHT != 0 {
            highlight
        } else {
            base
        },
    );
}

/// Minimal 3x5 bitmap glyphs (original drawing, zero external assets) for deterministic labels.
fn glyph_3x5(ch: u8) -> [u8; 5] {
    match ch {
        b'A' => [0b010, 0b101, 0b111, 0b101, 0b101],
        b'B' => [0b110, 0b101, 0b110, 0b101, 0b110],
        b'C' => [0b011, 0b100, 0b100, 0b100, 0b011],
        b'D' => [0b110, 0b101, 0b101, 0b101, 0b110],
        b'E' => [0b111, 0b100, 0b110, 0b100, 0b111],
        b'F' => [0b111, 0b100, 0b110, 0b100, 0b100],
        b'G' => [0b011, 0b100, 0b101, 0b101, 0b011],
        b'H' => [0b101, 0b101, 0b111, 0b101, 0b101],
        b'L' => [0b100, 0b100, 0b100, 0b100, 0b111],
        b'M' => [0b101, 0b111, 0b111, 0b101, 0b101],
        b'N' => [0b110, 0b101, 0b101, 0b101, 0b101],
        b'P' => [0b110, 0b101, 0b110, 0b100, 0b100],
        b'Q' => [0b010, 0b101, 0b101, 0b111, 0b011],
        b'R' => [0b110, 0b101, 0b110, 0b101, 0b101],
        b'S' => [0b011, 0b100, 0b010, 0b001, 0b110],
        b'T' => [0b111, 0b010, 0b010, 0b010, 0b010],
        b'U' => [0b101, 0b101, 0b101, 0b101, 0b111],
        b'V' => [0b101, 0b101, 0b101, 0b101, 0b010],
        b'W' => [0b101, 0b101, 0b111, 0b111, 0b101],
        b'X' => [0b101, 0b101, 0b010, 0b101, 0b101],
        b'Y' => [0b101, 0b101, 0b010, 0b010, 0b010],
        b'Z' => [0b111, 0b001, 0b010, 0b100, 0b111],
        b'3' => [0b110, 0b001, 0b010, 0b001, 0b110],
        b'+' => [0b000, 0b010, 0b111, 0b010, 0b000],
        b'-' => [0b000, 0b000, 0b111, 0b000, 0b000],
        _ => [0b111, 0b101, 0b101, 0b101, 0b111],
    }
}

fn draw_bitmap_label(
    canvas: &mut RgbaImage,
    x0: u32,
    y0: u32,
    x1: u32,
    y1: u32,
    label: &str,
    fg: Rgba<u8>,
) {
    let chars = label.as_bytes();
    if chars.is_empty() {
        return;
    }
    let cols = (chars.len() as u32) * 4 - 1;
    let avail_w = (x1 - x0).saturating_sub(8);
    let avail_h = (y1 - y0).saturating_sub(8);
    let scale = (avail_w / cols.max(1)).min(avail_h / 5).clamp(1, 4);
    let text_w = cols * scale;
    let text_h = 5 * scale;
    let start_x = x0 + (x1 - x0).saturating_sub(text_w) / 2;
    let start_y = y0 + (y1 - y0).saturating_sub(text_h) / 2;

    for (idx, &ch) in chars.iter().enumerate() {
        let rows = glyph_3x5(ch);
        let gx = start_x + (idx as u32) * 4 * scale;
        for (ry, &bits) in rows.iter().enumerate() {
            for rx in 0..3u32 {
                if (bits >> (2 - rx)) & 1 != 0 {
                    for sy in 0..scale {
                        for sx in 0..scale {
                            let px = gx + rx * scale + sx;
                            let py = start_y + (ry as u32) * scale + sy;
                            if px < x1 && py < y1 {
                                canvas.put_pixel(px, py, fg);
                            }
                        }
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod prompt_sheet_tests {
    use super::*;

    #[test]
    fn generates_distinct_deterministic_sheets_preserving_non_slot_pixels() {
        // Synthetic 512x512 icon sheet in the ps4_sheet layout with a sentinel outside the 29 slots.
        let mut synthetic = RgbaImage::from_pixel(
            PROMPT_SHEET_SIZE,
            PROMPT_SHEET_SIZE,
            Rgba([12, 34, 56, 255]),
        );
        // Sentinel in SHARE/unused corner (480, 480) must survive verbatim.
        let sentinel = Rgba([0xDE, 0xAD, 0xBE, 0xEF]);
        synthetic.put_pixel(480, 480, sentinel);

        let xbox1 = render_prompt_sheet(Some(&synthetic), PromptFamily::Xbox).unwrap();
        let xbox2 = render_prompt_sheet(Some(&synthetic), PromptFamily::Xbox).unwrap();
        let nintendo = render_prompt_sheet(Some(&synthetic), PromptFamily::Nintendo).unwrap();
        let keyboard = render_prompt_sheet(Some(&synthetic), PromptFamily::Keyboard).unwrap();

        assert_eq!(xbox1, xbox2);
        assert_ne!(xbox1.as_raw(), nintendo.as_raw());
        assert_ne!(xbox1.as_raw(), keyboard.as_raw());
        assert_ne!(nintendo.as_raw(), keyboard.as_raw());

        // Non-slot pixel preserved from the dump's icon sheet.
        assert_eq!(*xbox1.get_pixel(480, 480), sentinel);
        // 3-px outer glow margin around Cross [197..251, 81..134) must be cleared (no PS4 halo leak).
        assert_eq!(*xbox1.get_pixel(195, 100), Rgba([0, 0, 0, 0]));
        assert_eq!(*nintendo.get_pixel(195, 100), Rgba([0, 0, 0, 0]));
        assert_eq!(*nintendo.get_pixel(480, 480), sentinel);
        assert_eq!(*keyboard.get_pixel(480, 480), sentinel);

        // Slot pixels were replaced (no longer the uniform synthetic fill).
        assert_ne!(*xbox1.get_pixel(224, 107), Rgba([12, 34, 56, 255]));
        assert_ne!(*nintendo.get_pixel(210, 107), *xbox1.get_pixel(210, 107));
    }

    #[test]
    fn bbpr_encode_decode_roundtrip_and_rejects_malformed() {
        let img = render_prompt_sheet(None, PromptFamily::Nintendo).unwrap();
        let encoded = encode_bbpr(&img);
        assert_eq!(
            encoded.len(),
            16 + (PROMPT_SHEET_SIZE * PROMPT_SHEET_SIZE * 4) as usize
        );
        let decoded = decode_bbpr(&encoded).unwrap();
        assert_eq!(decoded, img);

        assert!(decode_bbpr(b"short").is_err());
        let mut bad_magic = encoded.clone();
        bad_magic[0] = b'X';
        assert!(decode_bbpr(&bad_magic).is_err());
        let mut bad_ver = encoded.clone();
        bad_ver[4] = 99;
        assert!(decode_bbpr(&bad_ver).is_err());
        assert!(decode_bbpr(&encoded[..encoded.len() - 4]).is_err());
    }

    #[test]
    fn generate_prompt_sheets_for_dump_discovers_sheet_or_falls_back() {
        let root = std::env::temp_dir().join(format!("uncharted-prompts-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let dump = root.join("dump");
        let install = root.join("install");
        std::fs::create_dir_all(&dump).unwrap();

        // Without unpacked sheet -> synthetic source.
        let files = generate_prompt_sheets_for_dump(&dump, &install).unwrap();
        assert_eq!(
            files,
            vec![
                "prompts/keyboard.bbpr",
                "prompts/manifest.json",
                "prompts/nintendo.bbpr",
                "prompts/xbox.bbpr",
            ]
        );
        let manifest: serde_json::Value =
            serde_json::from_slice(&std::fs::read(install.join("prompts/manifest.json")).unwrap())
                .unwrap();
        assert_eq!(manifest["source"], "synthetic");
        assert_eq!(manifest["slots"], 29);

        // With unpacked 512x512 dump sheet -> dump source and sentinel preserved.
        let sheet_path = dump.join("prompts/ps4_sheet.png");
        std::fs::create_dir_all(sheet_path.parent().unwrap()).unwrap();
        let mut base = RgbaImage::from_pixel(512, 512, Rgba([1, 2, 3, 255]));
        base.put_pixel(490, 490, Rgba([99, 88, 77, 255]));
        base.save(&sheet_path).unwrap();

        let install2 = root.join("install2");
        generate_prompt_sheets_for_dump(&dump, &install2).unwrap();
        let manifest2: serde_json::Value =
            serde_json::from_slice(&std::fs::read(install2.join("prompts/manifest.json")).unwrap())
                .unwrap();
        assert_eq!(manifest2["source"], "dump");
        let xbox =
            decode_bbpr(&std::fs::read(install2.join("prompts/xbox.bbpr")).unwrap()).unwrap();
        assert_eq!(*xbox.get_pixel(490, 490), Rgba([99, 88, 77, 255]));

        let _ = std::fs::remove_dir_all(&root);
    }
}
