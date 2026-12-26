# Hourglass Journal

Hourglass is an offline activity journal for macOS, Windows, iPhone and iPad. It stores selected observations in a local encrypted vault for passphrase-protected review.

![Hourglass journal creation window on macOS](docs/screenshots/unlock.png)

[Latest release](https://github.com/gv1shnu/hourglass/releases/latest) · [Desktop guide](docs/Desktop.md) · [Mobile guide](mobile/README.md)

## Run locally

For macOS or Windows, use Python 3.12 and follow the [desktop build guide](docs/Desktop.md). The platform build scripts use locally downloaded wheels.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Build on macOS with `sh Build-Mac.command` or on Windows with `.\Build-Windows.ps1`. Mobile builds require Xcode and XcodeGen. See the mobile guide for signing and App Group setup.

## How it works

The recorder seals observations with the journal's public key. Reviewing entries requires the passphrase-protected private key. Desktop sampling is enabled explicitly. On iPhone and iPad, a user starts a system broadcast.

## Known limits

Samples can miss brief activity and cannot establish attention. Captures may contain private information. There is no passphrase reset. Mobile device recording, signing and battery impact require platform testing.

## Licence

A project licence remains undecided. Desktop distributions bundle Qt/PySide6, which has LGPL/GPL or commercial licensing terms. PyInstaller has its own GPL licensing exception. Other dependencies retain their respective licences. Review the platform distribution obligations before selecting a project licence.
