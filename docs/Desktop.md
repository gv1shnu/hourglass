# Hourglass

Hourglass is an offline, password-protected time journal for your own Mac or Windows PC. It samples the foreground app and captures one still from the primary screen, the camera, or both. You choose the sources. The menu or taskbar indicates recording. There is no account, browser dashboard, cloud AI, or network service.

## Review my time

1. Click the Hourglass menu-bar icon on Mac or the tray icon on Windows and choose **Review my time…**. You can also restore the minimized Windows window. Enter your passphrase. Capture pauses while the journal is on screen.
2. Start with **Today**, **Last 7 days**, **All dates**, or an individual date. The overview shows total estimated minutes, observation count and the three apps with the most estimated time in the selection.
3. Type an app name to narrow the view. Pick an hour to see app-level totals and unestimated minutes. Click a timestamp to see the screen and/or camera stills that support it. Filtering never counts time spent in other apps as missing coverage.
4. Select **Finish review**. If automatic sampling was enabled, the app locks the journal and resumes in the background. **Pause sampling** persists across sleep, quit, and restart.

## Run a packaged build

The downloadable source archive includes independent macOS and Windows GitHub Actions workflows and local build scripts. No prebuilt installers are included. The intended packaged app bundles Python, Qt, the crypto library and platform bindings. End users need the corresponding OS, capture permissions and permission to run the locally built package. No separate Python installation, AI model, database server, ActivityWatch or screenpipe is required by the packaged design. Native builds, runtime dependencies on a clean machine, device capture, OS lifecycle events, and energy use still need testing on target hardware.

**Private GitHub repository.** Place the contents of the extracted Hourglass folder at repository root, including .github and .gitignore. Commit source on the default branch. In GitHub choose **Actions → Build macOS or Build Windows → Run workflow**. Download the artifact for Apple silicon, Intel Mac or x64 Windows. Extract the artifact and its platform-specific zip. The workflow uses the internet on the build runner to obtain dependencies and uploads the packaged app as a repository artifact. The desktop app operates offline. Developer builds use version ranges, and a future build can resolve different wheels. The repository needs only the source and build files. Keep vaults, credentials, build environments and personal evidence off GitHub.

- **Mac** — Move Hourglass.app to Applications and launch it there. Builds are ad-hoc signed for personal testing. macOS may request approval for a downloaded app or its login item. Use a stable bundle location for consent.
- **Windows** — Keep the extracted Hourglass folder in a permanent local location. Enable Developer Mode and run its Install-Windows.ps1 with Windows PowerShell. It registers the AppContainer package and creates a visible Hourglass shortcut in the current user's Startup folder. Launch Hourglass from Start. Removing that shortcut disables launch at sign-in.

## Build locally

Use a local, non-synced folder. Prerequisites are 64-bit CPython 3.12 (with venv and pip) on both platforms, macOS 14 or newer on Intel or Apple silicon, or x64 Windows 11 24H2 or newer. macOS Tahoe 26 is a target. The Mac script also uses the system codesign and PlistBuddy tools. Building the Windows camera observer requires x64 Visual C++ Build Tools and a Windows SDK on the build machine. It links the C runtime statically and ships inside the app. The Windows development installation uses Developer Mode and the built-in Windows PowerShell Appx module.

1. **Prepare dependencies on a connected build computer.** Use the same OS, Python version and CPU architecture as the target. Extract the project, open a terminal in the Hourglass folder, and run the applicable command. Copy the resulting wheels folder alongside requirements.txt on the offline build machine. If the wheels are already available, start at step 2.

   **macOS**

   ```sh
   python3.12 -m pip download --only-binary=:all: --dest wheels -r requirements.txt
   ```

   **Windows**

   ```powershell
   py -3.12 -m pip download --only-binary=:all: --dest wheels -r requirements.txt
   ```

   Keep the populated wheel folder with the project if you want subsequent builds to use identical packages. The requirements file specifies compatible version ranges. Each platform needs its own wheel folder.

2. **Build offline.**

   - **Mac** — From Terminal in the extracted folder, run `sh Build-Mac.command`. Move the Hourglass.app inside `dist/macos-arm64/` or `dist/macos-x86_64/` to Applications and open it there. The script applies a local ad-hoc signature and verifies the bundle. Keep one stable copy so that macOS can associate capture permissions with it.
   - **Windows** — With Developer Mode enabled, open Windows PowerShell in the extracted folder and run `.\Build-Windows.ps1`. The script registers the local package for your user. Launch **Hourglass** from Start. Keep the package folder in place. Directly launching the raw EXE bypasses package activation and the app refuses to capture outside AppContainer.
   - The build scripts install dependencies from the local wheels folder with `--no-index`. Build outputs and the temporary build environment live in the project directory. The build scripts run before the app and have ordinary user permissions. The installed journal does not run package managers.
   - To run just the core checks in the build environment, use `build/macos-$(uname -m)/env/bin/python -m unittest discover -s tests -v` on Mac or `build\windows-x64\env\Scripts\python.exe -m unittest discover -s tests -v` on Windows.

## Enable sampling

Open Hourglass, create a passphrase of at least 12 characters, select your sources and click **Enable automatic sampling**. Keep your passphrase somewhere safe. An existing Hourglass vault upgrades on its first successful password unlock. Earlier entries remain available and automatic sampling starts only after you enable it.

On Mac grant the selected Camera or Screen & System Audio Recording permission under Privacy & Security. Allow the Hourglass login item under General → Login Items if macOS requests approval. On Windows provide camera permission if prompted. Selecting Primary screen and enabling sampling consents to screen capture. The app captures still images and does not request audio.

The first observation begins shortly after starting. After each successful capture the next interval is approximately **5 minutes on external power or 10 minutes on battery**, including unknown power status. Unplugging during a session permits capture to continue. A power change affects the next interval selected. Hourglass checks camera availability separately at each observation. A busy, unavailable, denied or slow camera produces an encrypted reason in that entry and leaves the sampler running. If a selected display is unavailable, the observation still records the app and timestamp. Each source is tried again on its next scheduled sample. Recoverable recorder and vault-write failures are retried after a minute. If the disk fills, new samples can be saved once space becomes available.

While enabled, a lock, sleep, display sleep or session switch invalidates pending captures. Hourglass checks the active local desktop on resumption. It launches at user sign-in after reboot and can resume sampling without your passphrase. The machine can be off or asleep without a collector running. The app never requests a wake. **Quit until next launch** exits the process. OS-disabled login items, device restrictions and revoked permissions take precedence.

### Interviews and recording

For a scheduled interview or recording, open the Hourglass menu-bar or tray menu and check **Interview mode · keep the camera free** before starting the call. The same switch is in the unlocked journal. Enabling it releases any pending camera capture and prevents further webcam access until you turn it off. The setting survives sleep and restart. With screen capture enabled, screen snapshots and app timing continue. With only the camera selected, entries contain a timestamp, foreground app and skip reason. Screen captures can include call participants if they appear on your display.

With Interview mode off, the app checks the selected camera's device ID before opening it. macOS uses AVFoundation's other-app usage flag. Windows uses a bundled read-only Media Foundation sensor activity observer. A busy or unconfirmed state skips the webcam. While waiting for a frame Hourglass rechecks the device; contention releases it and discards the pending frame. It tries again at the next ordinary sample. Driver reporting can lag when two apps start at once, and some devices never provide a positive idle report. Interview mode removes that race by keeping Hourglass off the webcam for the entire session. [Apple camera usage flag](https://developer.apple.com/documentation/avfoundation/avcapturedevice/isinusebyanotherapplication) · [Windows sensor activity reports](https://learn.microsoft.com/windows/win32/api/mfidl/nn-mfidl-imfsensoractivitymonitor)

### What an hour means

If an editor was foreground at 10:58 and a browser at 11:03, Hourglass estimates two editor minutes in the 10:00 hour and three in the 11:00 hour. The browser observation appears at 11:03. The next eligible observation can establish another interval. Results show sample counts, estimated minutes, minutes without an estimate, and linked screen/camera stills for inspection. Idle input for at least five minutes adds a label to that observation. Reading, watching a lecture and stepping away can all produce the same idle signal.

A first or last isolated observation contributes zero inferred minutes. A pause, interruption, time-zone offset change, or gap longer than the scheduled interval plus thirty seconds breaks the estimate. Each hour uses the local date and UTC offset at capture, including half-hour time zones such as India. The journal does not interpret physical actions or identify websites inside a browser. Periodic observations can miss brief app switches. Foreground apps that the OS will not identify are labelled **Unidentified app**.

## Privacy and storage boundaries

- **Offline.** The Mac build declares App Sandbox and camera entitlements. The Windows package requests AppContainer and only the webcam capability. Both omit outgoing and incoming network capabilities. The app verifies its sandbox state before showing the journal. The supported launch paths use those manifests. No web views or cloud models are involved.
- **Writes.** The journal writer uses one SQLite vault, its transaction journal, and a single-instance lock in the vault directory. It encodes images in RAM before encrypting them. It does not save plaintext images, thumbnails, summaries or export files. Each OS also makes private container and temporary locations available to its frameworks. The sandbox does not express an exact “may write only this one SQLite file” rule. OS-managed caches, paging, crash reports or backups can follow the device's own configuration. Use a local account/device and backup settings appropriate to the sensitivity of the images.
- **Encryption.** A unique 16-byte salt and scrypt (N=131072, r=8, p=1) derive a 256-bit wrapping key from the passphrase. This wraps a random key bundle under AES-GCM. Every evidence record and hourly summary is separately encrypted twice with two independent 256-bit AES-GCM keys and fresh 96-bit nonces. The layer, record type and record ID are authenticated. A separate random key maps hours to opaque lookup IDs using HMAC-SHA-256. The vault has no password reset or recovery service. A copied locked database still discloses its size, row counts and filesystem modification times. Encryption authenticates records and does not detect deletion or restoration of an entire valid old vault.
- **Write-only capture.** The collector retains a recipient public key. Each new observation uses ephemeral X25519 and HKDF-SHA256 to derive separate inner and outer AES-GCM keys. It encrypts the evidence and a small hourly summary contribution under separate contexts. Opening the journal with the passphrase reconstructs the private key and folds new contributions into searchable hourly summaries in atomic batches. Only the image selected for review is decoded. The public key alone cannot recover existing evidence. It can create new ciphertext, so the vault is a personal journal, not a signed forensic record. The public key and source-enable bits are readable locally; a local attacker able to replace these could interfere with future captures.
- **In memory.** The viewer releases its vault keys when locked. The collector necessarily handles the current frame and foreground label briefly in memory. Python and native image buffers do not guarantee immediate erasure. An already compromised desktop is outside this protection.
- **Power.** Reduced sampling on battery limits camera activations. Actual energy use depends on the device and camera. The camera has a three-second budget and a selected screen has a seven-second timer. Session changes can cancel a burst earlier. Session checks before device access and committing frames complement OS interruption events. Hardware release and OS event delivery have latency.
- **Storage limits.** The vault grows with the available storage. New camera and screen images use lossless PNG at the pixel dimensions supplied by the capture device. Choose **View at full resolution** to inspect text and scroll across the image. Earlier JPEG entries retain their original quality. No automatic deletion. Quit before copying the entire Vault folder for an encrypted backup. Work on a copy if diagnosing a damaged database. The app never resets a damaged vault automatically. To start a fresh journal, quit and move the entire existing Vault folder to a private backup location.

**Vault locations**

| System | Normal location |
| --- | --- |
| Mac | In the local.hourglass.journal app container, under Data/Library/Application Support/HourglassLocal/Hourglass/Vault |
| Windows | In the HourglassLocal.Journal package's LocalState/Vault folder under the user's local Packages directory |

## Verify on the target device

Use a disposable passphrase and a non-sensitive screen for the first run. These checks have not been run on physical target hardware in this distribution.

| Check | Expected observation |
| --- | --- |
| Disconnect networking before launch | Create, capture, reopen and review an hourly entry entirely offline. |
| Inspect sandbox and network | On Mac inspect codesign entitlements. On Windows inspect the installed package manifest and the process AppContainer token. A process network monitor should show no network connections belonging to Hourglass. |
| Allow both sources while plugged in | The first entry has two individually timestamped images. The camera light turns off between captures, subject to camera-driver delay. |
| Start a real recording first, then leave Hourglass enabled for a sample | Verify uninterrupted video in the recorder, a camera skip in the journal, and the next scheduled observation. Repeat with a browser interview. |
| Enable Interview mode before a call, including during camera warmup | Hourglass releases the webcam and makes no further camera requests. Check app time and the selected screen evidence through two consecutive samples. Reboot to confirm the switch persists. |
| Deny camera permission or unplug the camera | Timeline continues with a skip reason. Camera-only configuration continues with app/time metadata. |
| Revoke selected screen access | The journal records the missing screen and continues app timing. Restoring permission permits future snapshots. |
| Lock, switch users, sleep or shut down while a camera frame is pending | No saved observation in the inactive interval. On return to your unlocked local session, enabled sampling resumes, including after reboot and sign-in. The viewer still asks for the passphrase. |
| Unplug power, pause manually, then reboot | First verify both sources work on battery. A manual pause survives the subsequent reboot. |
| Review a week, search for an app and click a timestamp | Period totals and shown samples reflect the filter. The corresponding evidence appears locally. Finish review resumes an enabled session. |
| Try to review with the wrong password | The vault stays locked. The correct password opens the hourly list and the linked images. |
| Observe power and writes for one hour | On the Mac use Activity Monitor's Energy view. On Windows use Task Manager and a filesystem trace filtered by process. Inspect writes outside Vault and distinguish app data from system/framework caches. |
| Restricted device or OS blocks capture/session APIs | Capture stays off. Review the displayed status and OS permissions. Keep the supplied sandbox configuration. |

## Existing projects

[ActivityWatch](https://activitywatch.net/) offers local app and website time tracking on Windows and macOS. [screenpipe](https://github.com/screenpipe/screenpipe) offers local screen history and optional connected features. Hourglass focuses on occasional evidence, password-only review, and unattended offline capture. Comparative accuracy, energy use and robustness have not been benchmarked.

Implementation references include [Apple App Sandbox](https://developer.apple.com/documentation/security/app-sandbox), [Windows app capability declarations](https://learn.microsoft.com/windows/apps/package-and-deploy/app-capability-declarations), [Windows session notifications](https://learn.microsoft.com/windows/win32/termserv/wm-wtssession-change), [Qt screen capture](https://doc.qt.io/qt-6/qscreencapture.html), and the [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
