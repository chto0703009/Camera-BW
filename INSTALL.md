# Install Camera-BW 0.2.0 on macOS

Camera-BW runs on Apple Silicon and Intel Macs with macOS 13 Ventura or later. Python and the RAW reader are included.

Version 0.2.0 supersedes 0.16.3 despite its lower version number. After replacing the previous app, check that the title bar shows 0.2.0.

1. Download the **Universal DMG** from [Camera-BW releases](https://github.com/chto0703009/Camera-BW/releases/latest).
2. Quit any running copy of Camera-BW. Open the DMG and drag **Camera-BW** into **Applications**.
3. Eject the disk image. In Finder, open **Applications** and double-click **Camera-BW**. If it opens, you’re done.

## Why macOS may block the first launch

Camera-BW uses a local (ad hoc) signature. It has no Apple Developer ID signature and has not been notarized by Apple. That means macOS cannot verify the developer’s identity or confirm that this build passed Apple’s automated malware checks. You may need to approve this copy yourself. You don’t need a developer account.

Only proceed if you trust the source and are confident the download is intact. **Stop if macOS reports malware or says the app is damaged.**

### Method 1 — System Settings (macOS 13 and later)

1. If macOS blocks Camera-BW because it cannot verify the app or developer, dismiss the alert without moving the app to the Trash.
2. Open **Apple menu  → System Settings → Privacy & Security**. Scroll down to **Security**.
3. Find the message naming **Camera-BW** and click **Open Anyway**. The button appears for about an hour after a blocked launch. If it has disappeared, try opening Camera-BW again.
4. Use Touch ID or enter your Mac password if prompted, then confirm that you want to open Camera-BW.

### Method 2 — Finder (macOS 13 Ventura and 14 Sonoma only)

1. In Finder, open **Applications**.
2. Hold **Control** and click **Camera-BW**, then choose **Open** from the shortcut menu.
3. Click **Open** in the confirmation dialog. If that option is missing, use Method 1.

Starting with macOS 15 Sequoia, the Finder shortcut no longer grants approval. Once approved, you can normally open this copy by double-clicking it. Other apps keep their usual security checks.

### Method 3 — Terminal (advanced)

Prefer Method 1 when available. Removing the quarantine flag can bypass the usual first-launch security check. It does not verify the app or change Gatekeeper settings for other apps.

Before proceeding, verify that you downloaded the DMG from the official Camera-BW release. In Terminal, type `shasum -a 256` followed by a space, drag the DMG into the window and press Return. Compare the result with the SHA-256 checksum published for that release. Stop if they differ.

After copying Camera-BW to **Applications**, open **Terminal** from **Applications → Utilities** and run the following command on the installed app.

```sh
xattr -d com.apple.quarantine "/Applications/Camera-BW.app"
```

If the command finishes without a message, open Camera-BW from **Applications**. If you see “No such xattr”, the flag is already absent. If macOS still blocks the app, use Method 1.

See [Apple’s guide to opening downloaded apps](https://support.apple.com/en-us/102445) and [what changed in macOS Sequoia](https://developer.apple.com/news/?id=saqachfa).
