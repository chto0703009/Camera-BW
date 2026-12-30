# Camera-BW 0.2.0 development guide

## Run from a checkout

Use macOS with the python.org build of Python 3.13.6 and Xcode Command Line Tools. The first installation downloads pinned wheels. The development environment includes the shared imaging suite, so its dependencies may require a newer macOS than the bundled application.

```sh
./setup.sh ensure
./setup.sh check
.venv/bin/python -m unittest discover
"./Start Camera-BW.command"
```

Double-click **Start Camera-BW.command** in Finder to start the source version. It creates a missing environment on first use. The launcher clears PYTHONHOME and PYTHONPATH and runs the project's own Python. If your base interpreter is elsewhere, set CAMERA_BW_PYTHON to its absolute path for setup.

| Command | Effect |
| --- | --- |
| `./setup.sh ensure` | Create the local environment if missing and verify installed packages. |
| `./setup.sh check` | Check the interpreter, isolation, versions, imports, compiled components and pip dependencies without installing packages. |
| `./setup.sh sync` | Recreate the environment from the current pins. |
| `./setup.sh rebuild` | Recreate after moving the project or changing machines. |

Sync and rebuild retain a timestamped backup and restore the old environment if setup fails. Keep .venv, its backups and local-config out of Git. The local reports are local-config/python_environment.json and local-config/python-lock.txt. The base suite pins are in requirements-suite.txt. Camera-BW adds PyObjC Core and Cocoa in requirements.txt. The smaller requirements-app.txt lists the main app libraries. Distribution builds use their own pins in universal_build.py.

## Source map

| File | Responsibility |
| --- | --- |
| main.py, histogram.py | AppKit windows, selections, live preview, histogram and export controls |
| camerabw/exposure.py | RAW decoding, black levels and shutter metadata |
| camerabw/flat.py | Flat field measurement and correction per Bayer channel |
| bw.py | FB+F, channel weights, scan exposure, density, crop and export |
| contacts.py, contact_window.py | Contact sheet generation, reopening, rotation and RAW selection |
| app_info.py, VERSION | Bundle identity and release version |
| universal_build.py, package_dmg.py | Universal build, architecture audit, source archive and DMG |

## Validate with a local scan

The unit tests use generated data. To exercise the GUI pipeline without saving over a previous result, set RAW to a supported negative having clear film borders.

```sh
work=$(mktemp -d)
.venv/bin/python main.py --check "$RAW" "$work/proof.tif" auto auto --formats
```

If detection fails, replace either auto argument with x0,y0,x1,y1 in visible sensor pixels (double both axes for coordinates from version 0.9.0). The first box selects FB+F and the second selects the crop. The test rotates the output twice, verifies Reset tones and writes three formats. To test a saved sheet, use `.venv/bin/python main.py --check-sheet "$SHEET" "$RAW_FOLDER"` with a sheet whose first RAW is available.

## Release a Universal 2 build

Use an Apple Silicon Mac with Rosetta, Xcode Command Line Tools and Universal 2 Python 3.13.6. Set UNIVERSAL_PYTHON if the executable is outside the standard python.org framework. The build downloads wheels for both architectures and combines the native libraries inside tmp/universal/env. It does not change .venv.

1. Update VERSION, CHANGELOG.md, README.md and INSTALL.txt. Then run `.venv/bin/python tools/build_user_guide.py` to rebuild docs/Camera-BW-User-Guide.pdf from the README. The guide uses frame 903 (docs/Example-903.png) as its example. Do not add other personal scans. Review MANIFEST.txt when adding files. Only listed files enter the source ZIP.
2. Run `./build.sh` for the application alone or `./build_dmg.sh` for a full release. The app is in tmp/universal/dist/Camera-BW.app.
3. Run `(cd dist && shasum -a 256 -c *.dmg.sha256)`. Open the DMG and check the app and Documentation folder. The app is ad hoc signed. There is no Apple notarization.
4. Keep release images, private photographs and local reports outside Git.

## RAW helper

The bundled helper uses LibRaw 0.22.1 for arm64 and 0.22.3 for x86_64. The internal camera41_raw_probe filenames and protocol identifiers preserve compatibility with the native decoder. The app can read older contact sheet metadata. No other checkout is required.

To rebuild a helper, unpack its matching archive from third_party/libraw into a temporary directory. Build the static library with the matching compiler architecture and deployment target. For example, from the project root on Apple Silicon with Rosetta, set ARCH to arm64 or x86_64.

```sh
set -e
case "$ARCH" in
  arm64) version=0.22.1 ;;
  x86_64) version=0.22.3 ;;
  *) exit 1 ;;
esac
src=$(mktemp -d)
tar -xzf "third_party/libraw/LibRaw-$version.tar.gz" -C "$src" --strip-components=1
(cd "$src" && MACOSX_DEPLOYMENT_TARGET=13.0 ./configure --host="$ARCH-apple-darwin" --disable-shared --enable-static --disable-openmp --disable-lcms --disable-jpeg CC="/usr/bin/clang -arch $ARCH" CXX="/usr/bin/clang++ -arch $ARCH" && make -j4)
CAMERA41_RAW_ARCHITECTURE="$ARCH" CAMERA41_LIBRAW_SOURCE="$src" MACOSX_DEPLOYMENT_TARGET=13.0 ./tools/build_raw_probe.sh
```

This replaces the selected helper in tools/bin. Check its --build-info output and run the RAW test before packaging.

## Publishing an immutable macOS release

1. Build with `./build_dmg.sh` from the release commit. The build writes both the versioned DMG and an identical `Camera-BW-Universal.dmg` in `dist/`.
2. Push the release commit. Save a GitHub **draft** with a matching tag such as `v0.2.0` targeting that commit. Attach the versioned DMG, its SHA-256 file, the guide and any examples. Leave the draft unpublished.
3. In **Actions → Publish or verify macOS release → Run workflow**, select **main**, enter the tag and check **Publish**. The workflow adds the stable filename if missing, checks both digests and publishes the draft as Latest. Leave Publish unchecked to prepare and check the draft without publishing.

The README button uses the stable filename. Publishing directly in GitHub skips the pre-publication step. Both filenames must already be attached if you do that. Once published, assets and the tag are locked. Corrections require a new version.

The workflow checks GitHub’s signed release attestation after publication. To verify a downloaded file yourself, run `gh release verify-asset v0.2.0 Camera-BW-Universal.dmg -R chto0703009/Camera-BW` with the actual tag. Releases through v0.16.0 predate this feature.
