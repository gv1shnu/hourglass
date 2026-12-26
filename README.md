# Hourglass Journal

[![Tests](https://github.com/gv1shnu/hourglass/actions/workflows/tests.yml/badge.svg)](https://github.com/gv1shnu/hourglass/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/gv1shnu/hourglass)](https://github.com/gv1shnu/hourglass/releases/latest)
![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Windows%20%7C%20iOS%20%7C%20iPadOS-blue)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Swift](https://img.shields.io/badge/swift-SwiftUI%20%2B%20ReplayKit-orange)

An offline activity journal for macOS, Windows, iPhone and iPad. Pick an hour, choose an observation, and inspect the screen evidence at full resolution. A local passphrase unlocks the journal.

**[Download the latest release](https://github.com/gv1shnu/hourglass/releases/latest)** · [Desktop guide](docs/Desktop.md) · [Mobile guide](mobile/README.md)

## How it works

```mermaid
flowchart LR
    subgraph Recorder["Recorder (no passphrase needed)"]
        A[Foreground app sample] --> C[Observation]
        B[Screen / camera still] --> C
        C --> D["Seal with journal public key<br/>(X25519 + HKDF + AES-GCM)"]
    end
    D --> V[(Local encrypted vault)]
    subgraph Reviewer["Review (passphrase required)"]
        P[Passphrase] --> K["Unlock private key<br/>(scrypt)"]
        K --> U[Decrypt observations]
        V --> U
        U --> R[Hourly timeline + full-resolution evidence]
    end
```

Recording never needs the passphrase, so a background recorder can't read past entries. Nothing leaves the device: no account, no backend, no analytics.

**Tech stack:** Python 3.12, PySide6 (Qt), `cryptography`, PyInstaller, PyObjC (macOS), WinRT and a small C++ camera watcher (Windows), SwiftUI, ReplayKit and CryptoKit (iOS/iPadOS), XcodeGen, GitHub Actions.

| Platform | What the project implements | How capture starts |
|---|---|---|
| macOS and Windows | Foreground app estimates, optional screen and camera snapshots, camera contention handling and hourly review | Enable once, then resume on sign-in or wake |
| iOS and iPadOS 17+ | Screen samples, optional manual camera photos, hourly observation counts and full-resolution review in a separate on-device vault | Start an Apple system broadcast and switch to the app you want to journal |

## Why use Hourglass alongside Screen Time?

Apple’s Screen Time can tell you how long you used Safari today. At the end of the week you might have a different question. *Which paper was I reading on Tuesday afternoon?* In Hourglass, you can open Tuesday’s journal, pick the hour, and zoom into a saved screenshot to read the paper’s title if it was visible when the snapshot was taken.

| What you want to know or do | Which tool fits |
|---|---|
| See daily or weekly app and website usage, count pickups or notifications, or set an app limit | Use Screen Time. It already provides these reports and controls. |
| Revisit what was visible during a particular hour | Use Hourglass. Each saved observation has a timestamp and can be reviewed locally with your passphrase. |
| Understand how long you spent on a mobile app | Use Screen Time for durations. Hourglass on iPhone and iPad counts snapshots during broadcasts you start. On desktop, it estimates time between eligible foreground-app observations. |

Hourglass takes periodic samples. A brief task can fall between them, and a screenshot cannot establish whether you were paying attention. The extra context also has a cost. Snapshots can contain private information and take up disk space. If an app-usage total answers your question, there is little reason to collect images.

[Apple’s guide to Screen Time reports](https://support.apple.com/guide/iphone/iphbfa595995/ios) · [Apple’s guide to Downtime and App Limits](https://support.apple.com/guide/iphone/iphb0c7313c9/ios)

## Engineering decisions

- **Separate recording from reading.** A recorder can seal an observation with the journal's public key. Reviewing it requires the passphrase-protected private key. Mobile uses CryptoKit, ephemeral X25519, HKDF and nested AES-GCM.
- **Preserve the evidence.** Screen observations use lossless PNG at the resolution supplied by the capture API. Empty intervals stay empty. Mobile reports counts; desktop estimates elapsed time between eligible observations.
- **Keep collection local.** The app has no backend, cloud model, analytics or sync. Desktop and mobile vault formats are independent. Mobile stores encrypted files in an app group protected by iOS file protection and excluded from backups. File creation times and sizes remain visible to the OS.
- **Respect the review screen.** The mobile broadcast extension checks a shared lock before saving a frame. The viewer holds that lock while visible and clears the unlocked view when its scene becomes inactive.

## Build and review

Choose one workflow in **GitHub → Actions**. Each can run independently. Run local commands from the repository root after completing the platform setup guide.

| Workflow | Local command | Output directory |
|---|---|---|
| Build macOS | `sh Build-Mac.command` | `dist/macos-arm64/` or `dist/macos-x86_64/` |
| Build Windows | `.\Build-Windows.ps1 -BuildOnly` | `dist/windows-x64/` |
| Build iOS | `sh mobile/build.sh ios simulator` | `dist/ios/` |
| Build iPadOS | `sh mobile/build.sh ipados simulator` | `dist/ipados/` |

The desktop builds share the Python recorder and vault. The mobile builds share Swift sources and the common XcodeGen spec in `mobile/base.yml`. Each mobile platform sets its own device family and bundle ID; its app and extension share a platform-specific App Group. To create a signed device archive, use the mobile guide below.

[Desktop setup, architecture and validation](docs/Desktop.md) · [Mobile build and device walkthrough](mobile/README.md)

The Python desktop suite runs with `python -m unittest discover -s tests` after installing its requirements. Each mobile workflow builds a single-device-family SwiftUI app and its matching ReplayKit extension for the simulator. A physical-device build requires Apple signing and matching App Groups.

**Project status:** source prototype. Desktop core tests run using simulated device events. Mobile simulator compilation, physical-device recording, signing, battery impact and real call compatibility need verification. This repository contains source and build instructions; its examples require no private journal data.

## Licence

A project licence remains undecided. Desktop distributions bundle Qt/PySide6, which has LGPL/GPL or commercial licensing terms. PyInstaller has its own GPL licensing exception. Other dependencies retain their respective licences. Review the platform distribution obligations before selecting a project licence.
