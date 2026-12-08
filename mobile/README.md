# Run Hourglass on your iPhone or iPad

### Build on a Mac

Install Xcode and XcodeGen. From the repository root choose one command.

| Platform | Simulator build | Open for development (from the mobile directory) |
|---|---|---|
| iPhone | `sh mobile/build.sh ios simulator` | `xcodegen generate --spec ios.yml && open HourglassiPhone.xcodeproj` |
| iPad | `sh mobile/build.sh ipados simulator` | `xcodegen generate --spec ipados.yml && open HourglassiPad.xcodeproj` |

The default identifiers are `local.hourglass.mobile` for iPhone and `local.hourglass.ipad` for iPad. Each scheme compiles one app and one matching broadcast extension from the shared source. Change the app's identifier through **HG_BASE_ID** in the corresponding platform spec. The derived extension ID ends in `.broadcast`; both targets need the App Group `group.<app bundle ID>`.

**Device build.** Register the app, extension and App Group with your Apple team and provision both targets. In Xcode select the matching scheme, team and connected device, then Run. Alternatively, set `HG_TEAM` and `HG_APP_ID` in your local environment and run `sh mobile/build.sh ios archive` or `sh mobile/build.sh ipados archive`. This produces a Release xcarchive for local signing/export through Xcode Organizer. The GitHub workflows produce simulator artifacts only.

**Existing installations.** Keep the previously installed app's bundle ID, App Group and signing team when updating it in place. In particular, the new iPad default has a different identity from the earlier universal target. Using that default creates a separate journal. If you already have iPad history, set the iPad spec to your original ID before building your personal update and keep the installed app until you have verified access.

### Try the journal

1. Create a passphrase of at least 12 characters. There is no password reset.
2. Tap the broadcast button, select Hourglass if prompted, and confirm **Start Broadcast**. Switch away from Hourglass. The system owns the recording indicator and stop control.
3. Use a non-sensitive test app for at least two sampling intervals. Stop using the system recording control. Reopen Hourglass, unlock and choose an hour. Select a time and toggle **Full resolution** to inspect the image. List times use local file creation times; the detail screen shows the timestamp inside the encrypted record.
4. On a physical device check portrait/landscape, lock/unlock, cancelled broadcasts, Low Power Mode, protected content and wrong passwords. Check that the review and password screens do not appear in the saved samples.

For a separate, user-initiated photo, tap **Add camera evidence** in the unlocked journal. The system camera presents the shutter, and the app stores the returned photo as PNG in the vault. The broadcast extension accepts video frames only and never opens the webcam or microphone. The app does not label other apps, estimate mobile app durations, automatically restart a stopped broadcast, import desktop vaults or monitor continuously after reboot. Start another system broadcast for a new session. Apple or a participating app may suppress protected content or interrupt a broadcast. Full-resolution encoding and screen broadcasting consume energy; device memory pressure may terminate the extension.

[ReplayKit documentation](https://developer.apple.com/documentation/replaykit)
