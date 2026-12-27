# Camera-BW release notes

## 0.16.3

- Switch between interactive Density and rendered Output histograms without changing the inversion method.

## 0.16.2

- Add optional soft clipping for shadows and highlights in both inversion methods. Histogram shading and clipping percentages follow the new limits.

## 0.16.1

- Publish immutable releases with a signed GitHub release attestation and a stable download link.
- Include first-launch instructions in the disk image.
- Fix invalid pixel values during RAW flat-field correction on affected Macs.

## 0.16.0

- Correct uneven light and lens falloff in RAW scans with a flat field. The correction is smooth, separate for each Bayer channel and stays active for the scans you open next.
- The guide uses frame 903 as its example.
- The FB+F reference button is now called Separate FB+F….

## 0.15.1

- Correct repeating Bayer black levels in both RAW helpers. Reject unsupported patterns and add synthetic DNG tests.
- Open scans with missing aperture metadata. Check the aperture manually when pairing such scans with a separate FB+F reference.
- Run FB+F measurement, perspective correction, crop detection and initial histogram calculations in background tasks.
- Replace existing photos and contact sheets after confirmation. Stage the new file before replacing the old one.
- Handle superscript characters in contact sheet filenames. Remove unused exposure series and dark-frame analysis code.

## 0.15.0

- Save every contact sheet as a single portrait A4 PDF with 36 frames per page. Reopen it with the original folder to select a scan. Legacy JPEG and TIFF sheets still open.

## 0.14.1

- Fit 36 frames on one portrait A4 contact sheet. Printing, JPEG and TIFF use four columns and nine rows. Older 28-frame sheets still open.

## 0.14.0

- Print contact sheets on portrait A4 with Command–P. Image numbers continue across pages of up to 28 previews. Choose a white print background to save ink.
- JPEG and TIFF sheets use the same portrait layout. Older six-column sheets still open.

## 0.13.0

- Adjust HEIF compensation from 0 to 100% or switch it off. The Valoi 915 curve starts at full strength on HEIC and HEIF scans.
- Film gamma, its value and Reset gamma are dimmed in Density mode.

## 0.12.0

- Open HEIC and HEIF negatives directly or from contact sheets. Sample the film base in the image.
- Auto perspective estimates a rectangular frame from four clear film edges. Turn it off to restore the original geometry. RAW processing is unchanged.

## 0.11.1

- Double-click a contact sheet preview to open its original RAW for conversion. A single click still selects the preview.

## 0.11.0

- Choose Density or Linear inversion below the histogram. Film gamma defaults to 0.60 and can be reset independently of tone controls.
- Preview, histogram handles and all three export formats use the selected curve. Linear exports include the gamma in their suggested filenames.

## 0.10.3

- Choose a black or white background when saving JPEG or TIFF contact sheets. Black is the default. White uses dark labels for printing.

## 0.10.2

- The sidebar now follows the histogram order from black point through midtones to white point.

## 0.10.1

- Both windows support resizing and native macOS full screen.
- The preview uses the available screen pixels. Histogram controls, sample markers, crop overlays and contact sheet thumbnails adapt to window size.

## 0.10.0

- Full visible sensor resolution for grayscale JPEG, TIFF 8-bit and TIFF 16-bit. No upscaling.
- Per-site FB+F normalization with local weighting in smooth areas. Image texture and noise can differ from 0.9.0.
- Histogram, crop coordinates and output dimensions now use the visible sensor grid. Contact sheets remain small.
- Rotation preserves the exact positions of individual sensor sites. The app caches preview pixels and exports in strips.

## 0.9.0

- Standalone project with an isolated Python environment and included RAW helpers for Apple Silicon and Intel.
- Updated application, menus, About panel, icon filenames, installer and contact sheet titles. New exports default to the _BW suffix.
- Existing contact sheets remain readable. The source archive includes the histogram, tests and environment tools.
- Retains FB+F detection, channel weighting, exposure advice, straightening, cropping, interactive tone controls, grayscale TIFF and JPEG output.
