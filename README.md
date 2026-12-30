# Camera-BW 0.2.0

[![Download Camera-BW for macOS](https://img.shields.io/badge/Download%20Camera--BW%20for%20macOS-0969da?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/chto0703009/Camera-BW/releases/latest/download/Camera-BW-Universal.dmg)

Camera-BW turns camera scans of black-and-white film into positive photographs on macOS. Make a PDF contact sheet for a roll, double-click a frame to open the original scan, and export a grayscale JPEG or 8-bit or 16-bit TIFF.

Version 0.2.0 follows 0.16.3. If Finder reports that the installed copy is newer, check the version in the title bar before replacing it.

## Why Camera-BW?

The clear edge of a developed negative tells you how much light passes through the film base and fog. Camera-BW uses that measurement as a starting point for black. You can then use the histogram to decide how much shadow detail to keep, where the midtones fall and how bright the highlights should be.

With a compatible RAW scan, Camera-BW measures each Bayer channel separately and combines the readings at full resolution. For iPhone HEIC and HEIF scans, it can straighten a tilted view using the four film edges. Try the same frame with density or linear inversion and adjust film gamma in linear mode. Processing runs locally on your Mac and leaves the originals untouched.

## Getting started

[Latest published installer and checksum](https://github.com/chto0703009/Camera-BW/releases/latest)

Camera-BW runs on Apple Silicon and Intel Macs with macOS 13 or later.

[PDF guide](docs/Camera-BW-User-Guide.pdf) · [Installation](INSTALL.md) · [Python and builds](PYTHON_ENVIRONMENT.md) · [Changes](CHANGELOG.md) · [License](LICENSE_NOTICE.md)

Open the DMG, drag **Camera-BW** into **Applications**, eject the DMG, then open the app from **Applications**. The packaged app includes its runtime.

### If macOS blocks Camera-BW on first launch

Camera-BW is signed locally (ad hoc) and has no Apple Developer ID signature or Apple notarization. macOS cannot verify the developer’s identity or confirm that the app passed Apple’s automated malware checks, so it may ask you to approve this copy.

Only proceed if you trust the download and it is intact. Stop if macOS reports malware or damage.

- **System Settings (macOS 13 and later)** — Dismiss the alert, go to **System Settings → Privacy & Security → Security**, click **Open Anyway** next to Camera-BW and confirm.
- **Finder (macOS 13 and 14 only)** — Control-click **Camera-BW** in **Applications**, choose **Open**, then click **Open** again. On macOS 15 or later, use System Settings.
- **Terminal (advanced)** — First verify the DMG against the release’s SHA-256 checksum. The following command removes the quarantine flag from the installed Camera-BW app and can bypass its first-launch security check. Prefer System Settings when available.

```sh
xattr -d com.apple.quarantine "/Applications/Camera-BW.app"
```

Open Camera-BW from **Applications**. See the [step-by-step installation guide](INSTALL.md) for details.

### Supported scans

Open HEIC and HEIF negatives or use RAW files such as CR2, CR3, NEF, ARW, DNG, RAF, RW2, ORF and PEF. RAW scans require an RGGB Bayer mosaic. HEIF uses rendered sRGB luminance. Phone processing limits density accuracy and prevents RAW exposure advice.

## Photographing the negative

Frame slightly wider than the exposed image. Keep a clean strip of clear developed film in view for the film base plus fog (FB+F) measurement. Including all four edges also helps the app straighten and crop the image.

If no clean border is visible, photograph clear, unexposed film from the same developed roll separately. Cover the central half of the frame with clear film. Keep the camera, image size, lighting, ISO, aperture and shutter speed unchanged. Load that RAW with **Separate FB+F…**.

A VALOI holder and a CS-LITE set to white light are one example. The exact lamp is optional. Use even, stable illumination and keep the film flat and parallel to the camera sensor.

## Resize and full screen

Drag an edge or corner to resize the main window or contact sheet. Click the green window button or press **Control–Command–F** to enter or leave full screen. The preview refits after resizing. The histogram and selection boxes follow the preview. Changing window size leaves the crop and exported pixel dimensions unchanged.

While selecting FB+F or Crop, scroll or pinch over the detail you want to inspect. Zoom ranges from 1× (fit) to 16×. Hold either Option key and drag in any direction, even at 1×. Option-click to center and fit the image again. Drag without Option to select. Zoom affects only the view.

## Quick start

1. Click **Open scan…** and select a scan of your negative.
2. After successful Auto frame, FB+F selection opens automatically. Otherwise choose **Select FB+F in image**. Check the yellow sample and click **Use FB+F**, or drag over a clear, even area of developed film. Avoid edge markings, perforations and direct light. FB+F means film base plus fog.
3. For RAW only, click **Separate FB+F…**. Use the same developed film, camera, image size, lighting, ISO, shutter speed and aperture. The app samples the central half of the reference width and height. If a manual lens reports no aperture, verify that both scans used the same setting.
4. Click **Crop**. Inspect the yellow frame and choose **Use crop**, or drag your own rectangle. Click **Crop** again to cancel. Use **Turn 90°** to rotate the result clockwise.
5. Check the positive. FB+F sets black. **Reset tones** restores black to FB+F (ΔD 0.000) and recalculates white and midtones for the current crop. It preserves FB+F selection, cropping, straightening and rotation. Drag the white handle to fine-tune highlights. Increase **White point** to retain more highlight detail. A higher **Midtone exponent** darkens midtones.
6. Select **TIFF 16-bit** (default), **TIFF 8-bit** or **JPEG** (8-bit, quality 95) next to **Save…**, then save. Confirm **Replace** to overwrite an existing export. Each single-channel image embeds the Gray Gamma 2.2 profile. Keep this profile when opening the file in Photoshop. The 360 ppi tag does not resample the image.

## Suggested film base plus fog

The teal lines show the estimated boundaries of the exposed frame. The yellow rectangle shows one continuous area of clear film outside the frame. Check for edge markings, perforations, holder shadows and stray light before accepting. Click **Cancel FB+F** to leave selection without accepting. A manual selection immediately replaces the proposed rectangle. If no proposal appears, select a patch manually or use a separate reference.

The detector follows the orientation selected on the contact sheet. It requires a supported transition on at least three sides, then compares intact rectangles near the observed edges. Each rectangle must contain at least 256 Bayer cells. It checks all four channels independently. Pixel CV is the standard deviation divided by the mean. Tile CV compares local means across the rectangle, using tiles of roughly 8 × 8 cells.

The initial thresholds for automatic selection are 3.5% pixel CV, 1.3% tile CV and a maximum 4% deviation of any tile mean from its channel mean. These are working limits for the proposal. A uniform patch can still be the wrong material. No values are combined across disconnected areas. The selected rectangle is measured again at full resolution when accepted.

## Flat field

Uneven light and lens falloff shift the measured density across the frame. A flat field corrects this for RAW scans.

1. Remove the film and any holder edges from the frame. Photograph the bare light source with the same camera, lens, focus, distance, aperture and light as the scans. The shutter speed may differ. Avoid clipping.
2. Open a scan, click **Flat field…** and choose that RAW. Then select FB+F. Adding or removing a flat field resets FB+F, the crop and the tones.
3. The flat field stays active for the scans you open next, until you click **Remove flat field** or quit. A scan with another camera, image size or aperture opens without correction, and the status line says so.

The app checks camera, image size and aperture. It cannot check the lens, focus, distance or light. It rejects flat fields that are clipped, too dark, not blank or that fall off by more than 2 EV.

Each Bayer channel is measured as medians of tiles of about 128 × 128 cells and interpolated between tile centers. The correction therefore covers gradual changes in light and color. It does not remove dust or add the noise of the flat field. Clipping and headroom are still judged on the original sensor values. A separate FB+F reference receives the same correction. HEIF scans and contact sheets are not corrected.

## Straightening and cropping

**Auto frame** opens HEIC and HEIF scans in landscape when all four outer edges are visible against a dark surround. It keeps the film border plus about 2% of the shorter film dimension on each side and rotates tall frames 90° counterclockwise. If detection fails, the entire scan is retained. Uncheck Auto frame before FB+F for the original framing. The source file stays unchanged.

For **HEIC and HEIF**, include all four film edges and sample FB+F in the image. **Auto perspective** is on by default. After FB+F it estimates the frame proportions from opposite edges and rectifies a tilted view before cropping. It also aligns slightly rotated frames with wide margins when the edges agree. If the frame is already aligned or the edges are uncertain, the image stays unchanged. Clear the checkbox to see the original geometry. Changing the setting resets the crop, fine rotation and white point. It cannot correct lens distortion or curled film.

**Straighten** is a separate option for small rotations. After you select FB+F, **Crop** estimates tilt from the inner film edges. At least three reliable edges must agree. For angles from 0.05° to 3°, the app rotates the original floating-point density data using bicubic interpolation before calculating the proposed crop. This corrects the film angle independently of the orientation of the subject.

The app looks for the transition from clear film to the denser image on all four sides. It adds a small inner margin and fits a 3:2 frame inside the result when the measured aspect ratio is within 3% of that format. Review the frame before accepting it.

If only three edges are visible, the app leaves a small margin on the fourth side. With fewer edges, draw a frame manually. The app checks manual selections against available film bounds, the sensor limits and any empty corners after straightening. It leaves two pixels for interpolation when rotating. The status line reports any adjustments in pixels. **Reset** removes the crop and fine rotation. Auto frame and Auto perspective keep their current settings.

## Interactive histogram

After FB+F and each crop, Camera-BW estimates midtones from the median image density. It limits automatic brightening and keeps the exponent between 0.93 and 1.35. With full HEIF compensation the automatic exponent rises toward 1.25 to offset the curve’s midtone lift. This effect tapers off for dark frames and lower compensation settings. New contact sheets use the same rule. Click **Auto** beside the midtones to recalculate after changing the black point, white point or inversion method.

After selecting FB+F, drag the handles below the preview. Black sets the shadow cutoff, white sets the highlight cutoff, and gray selects the density rendered as 50% gray. Drag gray left to brighten midtones or right to darken them. Double-click gray to reset the exponent to 1. The sidebar follows the histogram from left to right. **Black point** is at the top, **Midtone exponent** in the middle and **White point** at the bottom. The sliders and handles stay synchronized.

**Histogram · Density** (default) shows the crop before tone adjustments. Heights use a square-root scale. Shading shows clipping. Values outside the range collect at the ends.

**Histogram · Output** shows the rendered positive on a 0–255 scale with linear counts. Use the sliders to adjust tones. A sampled preview updates while dragging, followed by full counts from the 16-bit result before file encoding. Switching histograms leaves the image unchanged.

## Black and white points

**Black point** starts at ΔD 0.000 for each RAW, using FB+F as the reference. Move left to lift shadows or right to deepen blacks. Black and White show the percentages clipped to each limit. **Reset black** returns to zero and preserves the white point and midtone exponent.

The slider spans −0.300 to +0.600 ΔD. Its upper limit stays at least 0.001 ΔD below white. Lowering white can therefore lower black.

Automatic white starts at the 99.9th percentile of 4 × 4 block medians, ignoring the outer 5% on each side. To reduce the influence of small reflections, the estimate is capped at the 95th percentile plus the distance from the median to that percentile (at least 0.10 ΔD). The cap never falls below the 99th percentile. Contact sheets use the same limit. RAW proofs start at the 99.7th percentile of thumbnail densities. Check White % and raise the white point when highlight detail matters.

**Soft clipping** (on by default) rounds the transition to black and white in both methods. It retains detail just beyond each point and leaves the middle 80% of the density range unchanged. Histogram shading follows the new clipping limits.

## Inversion method

Use the menu below the histogram to compare **Density** (the default) with **Linear inversion**. Both use the same FB+F, crop, black point and white point. The gray handle tracks 50% gray. For HEIC and HEIF, **HEIF compensation** starts at 100%. It lifts shadows and midtones after either inversion using a curve fitted to one iPhone 16 Plus negative and its Valoi 915 scan. Adjust the strength from 0 to 100% or clear the checkbox to bypass it without losing the setting. Preview and exports use the same strength. RAW images are unaffected.

**Film gamma** is enabled only for **Linear inversion** and sets the assumed slope of the film curve. Adjust it from 0.20 to 1.60. **Reset gamma** returns to 0.60, a starting estimate for the film. **Reset tones** preserves film gamma. The method and gamma stay selected as you open other scans until you quit.

## RAW processing

Camera-BW converts each visible RAW photosite into one grayscale pixel. LibRaw resolves repeating black levels for the four Bayer positions. A pattern that cannot be reduced to four levels stops conversion with a warning. It divides the black-corrected reading by the FB+F median for its own channel (R, G1, G2 or B). This assumes the developed image is neutral. Tint, uneven illumination or a poor FB+F sample may cause a fine grid pattern.

In smooth areas a symmetric 3 × 3 neighborhood combines the four Bayer phases in proportion to their FB+F signals. As a site differs from this local estimate by 0.5% to 2%, the app progressively restores its individual reading. Stronger differences retain the site reading. More grain and noise may be visible than with the previous four-site average.

Net density is D = −log10(max(T, 0.000001)), where T is transmission. Clip D to the black and white points B and W. Density mode uses (D − B) / (W − B). Linear inversion estimates relative exposure as (10^((D − B)/γ) − 1) / (10^((W − B)/γ) − 1) and applies Gray Gamma 2.2 encoding. Both modes then apply the midtone exponent. The linear model assumes a constant film slope and does not model the toe or shoulder.

## Example 903

[Download the example scan](https://github.com/chto0703009/Camera-BW/releases/download/v0.16.1/Valoi_20261221_903.CR2) (CR2, 73 MB) to try Camera-BW and compare your result with the values below.

The full visible frame is 8736 × 5856 pixels. To keep it, skip cropping or click **Reset** under **Frame**. Contact sheets and screen previews remain downsized. The export uses the full pixel grid inside the crop. Coordinates below are pixels in left, top, right, bottom order with exclusive right and bottom bounds, in the original sensor orientation.

- Suggested FB+F sample [8496, 4272, 8696, 5088]. Scan exposure 1/25 s with 0.754 EV headroom in G2.
- Suggested crop [188, 133, 8411, 5615] after straightening by 0.54°. It measures 8223 × 5482 pixels.
- Estimated white point ΔD 1.288. Turn the result 180°.

## Development

From the repository root, run the following commands with Python 3.13.6 installed.

```sh
./setup.sh ensure
./setup.sh check
.venv/bin/python -m unittest discover
"./Start Camera-BW.command"
```

See [Python and builds](PYTHON_ENVIRONMENT.md) for environment recovery, tests and packaging.

## About

Christer Törnkvist developed Camera-BW. ChatGPT (OpenAI) provided most of the AI assistance, with additional support from Claude (Anthropic).

Christer Törnkvist\
[Christer@borgasundsfotografiska.se](mailto:Christer@borgasundsfotografiska.se)\
GNU General Public License v3 (GPL 3). The source headers specify GPL-3.0-or-later.

## Universal disk image

On an Apple Silicon build Mac with Rosetta, Xcode Command Line Tools and the python.org Universal 2 build of Python 3.13, run `zsh build_dmg.sh`. The build downloads pinned wheels from PyPI, combines the native NumPy, Pillow and LibRaw components, and bundles Python. An isolated environment under tmp/universal keeps the development builds separate. The source archive includes the RAW decoder, both probe binaries and their LibRaw sources. Set UNIVERSAL_PYTHON to use another compatible interpreter. All RAW components are included in this repository.

The script checks Mach-O architectures, deployment targets, signatures and the mounted disk image. The DMG and its SHA-256 checksum appear in dist. This build uses ad hoc signing without Apple notarization.

## Scan exposure check

The scan indicator appears above the preview after you select film base plus fog (FB+F) or load a matching reference. It checks the digital camera exposure used to scan the negative. It cannot determine the original film exposure. Measure clear developed film without perforations, writing or direct light. A separate reference needs the same camera, geometry, illumination, ISO, aperture and shutter speed.

- **Green** means the current shutter speed is suitable. A one-third-stop increase is shown as optional when the FB+F sample has no clipped pixels and enough headroom.
- **Orange** suggests a longer scan for more signal or a shorter scan for more headroom when the sample is close to saturation.
- **Red** means check the warning. Shorten the exposure if a channel clips. Uneven samples, extremely weak signals or mismatched references require a new check.

The app reads the shutter speed from RAW metadata and checks R, G1, G2 and B independently against their black-corrected linear limits. It uses the RAW white level if a limit is unavailable. Headroom is measured at the 99.9th percentile. The target minimum is 1/3 EV per channel. A clipped fraction of 0.01% or more in any channel invalidates the sample. A previously accepted FB+F remains active if a replacement fails.

Trial settings assume a linear response and an unchanged light source, aperture and ISO. Increases use nominal one-third-stop steps with a 0.10 EV reserve and a maximum two-stop increase per test. Clipping hides the true peak, so the first reduction is a trial of two thirds of a stop or one stop. Check FB+F again after changing the shutter. The check covers the selected base area only. It cannot detect brighter regions elsewhere or change camera settings.

## Contact sheets

Click **Contact sheet…** and then **Choose folder…**. The browser lists supported RAW and HEIF files directly in the folder in natural filename order. It skips hidden files and subfolders. RAW proofs retain the full frame. HEIF proofs use Auto frame when enabled. You can select a frame as soon as its preview appears. **Stop** ends processing after the current file. A stopped sheet contains only the files processed so far.

**Rotate 180°** turns every preview on every page, including frames still loading. Click again to undo. Filenames stay upright and in the same order. Saving preserves the displayed orientation. Opening a scan from the sheet carries the rotation through FB+F selection, cropping and export. The original file stays unchanged. For older sheets without orientation metadata, the default _Contact_Sheet_180.tif suffix indicates rotation.

Use **Previous** and **Next** to browse 12 previews per screen. Double-click a thumbnail to open its source file. You can also click once to select it, then press Return or click **Open for conversion**. The main window reads the original scan. After Auto frame, review the yellow FB+F suggestion or draw a new sample. The proof does not commit a measurement. Click **Contact sheet…** to return to the same selection.

Choose **Save PDF…** or press **Command–S** in the contact sheet window. All previews go into one portrait A4 PDF, with four columns and nine rows per page. Frame 37 starts the next page. Choose **Black** (default) or **White (save ink)** in the save dialog. To print directly, use **Print A4…** or **Command–P**. Select **White print background** for a lighter print.

Choose **Open sheet…**, select your Camera-BW PDF and locate the original folder. Double-click a preview to open its source. Camera-BW checks filenames, sizes and modification times and marks missing or changed files unavailable. Keep the original PDF from **Save PDF…**. Printing to PDF or editing the document may remove the information needed to reopen it. Older Camera-BW JPEG and TIFF sheets still open. Single-image exports remain available as JPEG and 8-bit or 16-bit TIFF.

New HEIF proofs use Auto frame, suggested FB+F, perspective correction, straightening and automatic cropping when supported. The sheet uses the Auto frame, Auto perspective, Straighten, Soft clipping and HEIF compensation settings at folder selection. When automatic framing, FB+F or cropping fails, a **No auto** caption marks a plain positive without HEIF compensation, soft clipping or automatic tone adjustments. Any successful framing is retained.

Proofs fit 540 × 360 pixels. Open a scan to review FB+F before conversion.

Click **Apply Auto** to update all pages from unchanged originals, keeping the order and rotation. Missing or changed originals are skipped. Use **Save PDF…** to save the result.
