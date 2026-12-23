# Silksong iOS

An unofficial iOS build tool for *Hollow Knight: Silksong*.

Unity IL2CPP converts the IL code in the game's original managed assemblies into C++, which is then compiled into ARM64 machine code and runs with Unity's native iOS runtime.

Rendering uses the native Metal backend, with no instruction emulation or additional graphics API translation and almost no additional performance overhead.

This project does not include any official game assets. You need to build from your own purchased copy of the macOS game.

## Notice

**This project is completely free. Please support the developers and buy the original game.**

Do not sell or pay for IPA packages, paid groups, testing access, or similar offers. If you have paid for any of these, request a refund immediately.
## Prerequisites
- Mac (M-Series or Intel)
- Steam copy of Hollow Knight or Hollow Knight: Silksong (versions Silksong 1.1.33404 or Hollow Knight 1.5.12620 confirmed working)
- Xcode
- Python 3.10 or newer
- Free disk space: about 25 GB for the build, plus the game copy (about 8 GB for Silksong, 6 GB for Hollow Knight), plus about 10 GB for Unity

## Quick start
For Silksong, run in the repository directory:

```sh
./build_silksong.sh
```

For Hollow Knight, run: 
```sh
./build_hollow_knight.sh
```

## Features

- On-screen touch controls with a layout editor.
- iOS controller, external keyboard, and mouse support.
- Original graphics and frame rate settings, with support for the iPad's aspect ratio.
- Logging and performance overlay options in system Settings.

[Saves and App Updates](#saves-and-app-updates) · [Support and Testing](#support-and-testing)

## Build Description


```text
python3 build.py resources     Convert resources
python3 build.py prepare       Generate the iOS project
python3 build.py native        Build an unsigned IPA
python3 build.py resource-zip   Package resources as a ZIP
```

Run any command with `--help` to see its options.

## 

### Dependencies and Sources

| Item | Where to get it |
| --- | --- |
| Hollow Knight: Silksong | Purchase on Steam and download the macOS version |
| Python 3.12 | Install using your preferred method |
| Unity 6000.0.61f1 | Install the Editor and iOS Build Support through Unity Hub |
| Xcode | Open it once after installation to finish installing its components |
| Unity Input System 1.14.2 | Install through Unity Package Manager, or download the [official package](https://download.packages.unity.com/com.unity.inputsystem/-/com.unity.inputsystem-1.14.2.tgz) |
| UnityPy, astc-encoder-py, texture2ddecoder, Pillow, etc. | `python3 -m pip install -r requirements.txt` |
| xcodeproj 1.27.0 | `gem install xcodeproj -v 1.27.0 --no-document --user-install` |

The repository's code is licensed under [MIT](LICENSE).

### Build Your Own IPA

Complete the following steps on a **Mac (Apple Silicon or Intel)**. 

###  Automatic build script

Install Xcode (open it once) and Python 3.10 or newer, then run this in the repository directory:

```sh
./build_silksong.sh
```

The script sets up the Python environment and the Ruby gem, then:

- Finds the Steam game, or asks you to drag `Hollow Knight Silksong.app` into the Terminal window. It reads the game's version and the Unity version it was made with, and stops if the scripts don't support that Unity version.
- Finds Unity 6000.0.61f1 with iOS Build Support, or offers to install it with the [Unity CLI](https://docs.unity3d.com/hub/unity-cli) You can also install Unity through Unity Hub yourself and drag `Unity.app` into the window.
- Asks for the bundle ID and the number of parallel jobs (the native compile defaults to the number of CPU cores).
- Copies the game to `build/game-<version>` so Steam updates can't affect the build, downloads the Input System package, converts resources into `build/resources-<version>`, prepares `build/native-<version>`, and compiles the IPA.
- Puts the IPA and, if you want, the resource ZIP into `build/output`, and tells you whether the resource pack changed since your last build.

Answers are saved in `build/config.json`, so later runs only need Return. `./build_silksong.sh --yes` accepts them all without asking. Running the script again resumes an interrupted resource conversion. If the repository files or settings haven't changed since the last `prepare`, it reuses the project and its compile cache. Otherwise it prepares a fresh project and keeps the last one as `native-<version>.previous`.

The sections below describe the same steps done by hand.

## Manual Build

Install the game through Steam on your Mac. The app is usually saved to:

```text
~/Library/Application Support/Steam/steamapps/common/Hollow Knight Silksong/Hollow Knight Silksong.app
```

Check the version under `CFBundleShortVersionString` in `Contents/Info.plist`. If Steam has already updated the game past 1.1.33404, download that release from the Steam console (`open 'steam://open/console'`) with `download_depot 1030300 1030302 <manifest>`, using the manifest ID that SteamDB lists for 1.1.33404 in depot 1030302.

Copy the entire `.app` directory, not just its Data folder, to a location Steam does not update, such as `$HOME/SilksongBuild/game-1.1.33404/`. Converted resources only match the exact game files they were made from, so a Steam update during a build breaks them.

### Prepare the Tools

1. Install Python 3.12.
2. Install Unity 6000.0.61f1 for your Mac's processor (Apple Silicon or Intel) through Unity Hub, with iOS Build Support selected.
3. Install and open Xcode to finish installing its components. The native build was tested with Xcode 26.6.
4. Install the Ruby dependency in Terminal: `gem install xcodeproj -v 1.27.0 --no-document --user-install`.

Allow at least 20 GB of free disk space for the build.

### Install Build Dependencies

Open Terminal in the repository directory, then create and activate a Python environment:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Download and extract the official Input System 1.14.2 package:

```sh
buildRoot="$HOME/SilksongBuild"
mkdir -p "$buildRoot/input-system-1.14.2"
curl -fL 'https://download.packages.unity.com/com.unity.inputsystem/-/com.unity.inputsystem-1.14.2.tgz' -o "$buildRoot/input-system-1.14.2.tgz"
tar -xzf "$buildRoot/input-system-1.14.2.tgz" -C "$buildRoot/input-system-1.14.2"
```

Run the remaining commands in the same Terminal session.

### Convert Resources and Generate the Project

These commands use the game copy from above and the default Unity Hub path. Adjust them to match your installation:

```sh
gameData="$buildRoot/game-1.1.33404/Hollow Knight Silksong.app/Contents/Resources/Data"
unityData='/Applications/Unity/Hub/Editor/6000.0.61f1/Unity.app/Contents'
inputSystem="$buildRoot/input-system-1.14.2/package"
resourceOutput="$buildRoot/resources"
nativeOutput="$buildRoot/native"

python3 build.py resources --game-data "$gameData" --output "$resourceOutput" --jobs 2
python3 build.py prepare --game-data "$gameData" --unity-data "$unityData" --input-system "$inputSystem" --resources "$resourceOutput" --output "$nativeOutput" --bundle-id 'org.example.silksong.personal'
```

If resource conversion is interrupted, run the same command to resume. Add `--refresh` to convert everything again.

`prepare` requires an output directory that does not already exist. Choose a new `nativeOutput` path when regenerating the project.

The default version is 1.1.0, build 43. Change these with `--version` and `--build-number`. Keep the same `--bundle-id` when updating an existing installation.

### Build the IPA

Once the project is ready, run:

```sh
python3 build.py native --work "$nativeOutput"
```

The IPA and logs are under `$buildRoot`:

```text
native/output/SilksongNative-1.1.0-unsigned.ipa
native/logs/
```

Running `native` again reuses the build cache in that directory. The cache only works in the directory where it was created, so do not copy it into a new output directory. Install to your device using sideloading tools of your choice.

### Import Resources

Resource conversion creates `$resourceOutput/SilksongResources-v1`, containing scenes, textures, music, sound effects, animations, fonts, UI, and other data. The folder is about 2.84 GB. Copy it directly, or package it as a slightly smaller ZIP:

```sh
python3 build.py resource-zip --resources "$resourceOutput" --output "$buildRoot/SilksongResources-v1.zip"
```

1. Open the app once after installing the IPA.
2. Connect your Mac and iPad over USB, then drag the resource ZIP into the Hollow Knight: Silksong app folder.
3. Tap the ZIP in Files on your iPad to extract it. Place the `SilksongResources-v1` folder under On My iPad → Hollow Knight: Silksong. You can also copy the extracted folder directly.
4. Make sure the folder is not nested inside another folder with the same name. The correct structure is shown below. After importing, close the app from the app switcher and reopen it.

```text
Documents/
  SilksongResources-v1/
    pack.json
    resource-index.json
    aa/StandaloneOSX/...
```

### Performance and Diagnostics

Adjust these options in the touch controls' Options panel in the game, or in iPadOS Settings: open Hollow Knight: Silksong there (under Apps on iPadOS 18 and later). The Options panel also works where iPadOS Settings can't show the app, such as in LiveContainer. Except for the Performance Overlay in the Options panel, changes take effect the next time the game starts: close the app from the app switcher and reopen it.

- Show Notice: show the notice every time the game starts (iPadOS Settings, or the notice page itself).
- Check Resources on Next Launch: use after importing new resources or when troubleshooting.
- Diagnostic Logs: write resource loading and other logs to a file.
- Performance Overlay: show the frame rate and memory use in the top-right corner. Memory is shown as used / limit; iOS closes the game when it reaches the limit. It can also be switched in the touch controls' Options panel, where it takes effect immediately.
- Show Startup Details: display diagnostic text on screen.

The notice is shown by default. Set “On Next Launch” to “Go Straight to Game” on the notice page to skip it. Logs and the performance overlay are off by default.

To troubleshoot, enable Diagnostic Logs, restart the app, reproduce the issue, and export `native.log` from the app's Documents folder. Lines starting with `NATIVE_MEMORY` record memory use at scene changes, every 10 seconds, and at each new high; if the game closes without a crash report, the last of these shows how close it was to the limit.

If a build fails, check the logs in the output directory. If a patch target does not match, check the game and Unity versions first.

### Touch Controls

The on-screen controls appear once the game starts. Tap the Options button at the top to switch between Menu and Play controls, choose a right-hand, left-hand, or compact layout, hide the controls when using a controller, customize the position, size, and opacity of each button, or turn the performance overlay on or off.

The buttons press the game's default keyboard keys, so keep the default keyboard bindings in the game's settings. The button artwork in `src/touch/` comes from [hollow-games-ios-builder](https://github.com/huzaifahshahid71-ops/hollow-games-ios-builder) and is not covered by the MIT license; see `src/touch/CONTROL-ARTWORK-NOTICE.md`.

## Hollow Knight (experimental)

The same tools also build the original *Hollow Knight* (game version 1.5.12620, which uses the same Unity 6000.0.61f1). Build it from your own Steam copy of the macOS game:

```sh
./build_hollow_knight.sh
```

The script works like `build_silksong.sh` and shares its Unity install, build folder and job settings; its own answers are saved separately in `build/config.json`. It finds the Steam game (`steamapps/common/Hollow Knight/hollow_knight.app`) or asks you to drag `hollow_knight.app` into the Terminal window, then:

- Copies the game to `build/hollow-knight-game-<version>` and converts its textures to ASTC into `build/hollow-knight-resources-<version>`. The A12X and similar iPads can't display the game's desktop texture formats.
- Prepares `build/hollow-knight-native-<version>` and puts the IPA into `build/output`.

Unlike Silksong, Hollow Knight has no resource pack: everything is inside the IPA (about 1.3 GB, about 5.5 GB once installed), so installing the IPA is enough.

By hand, the steps are `build.py resources`, `prepare` and `native`, as for Silksong, with Hollow Knight's Data folder as `--game-data` and no `resource-zip` step. `build.py` recognizes the game from its files.

Notes:

- The camera fills the whole 4:3 screen instead of showing black bars. Because the game was designed for wider screens, some rooms may show a little past their top or bottom edge.
- A DualShock 4 uses the game's PlayStation layout: the touchpad click opens the inventory.

## Saves and App Updates

### Save Location

Saves are stored in the app's `Documents/default/` folder. On your iPad, open Files → On My iPad → Hollow Knight: Silksong → default. Files `user1.dat` through `user4.dat` correspond to save slots 1 through 4. You can edit them with a save editor.

Close the game completely from the app switcher before backing up or replacing saves. Copy the entire `default` folder to back up all slots, and put it back in the same location to restore them.

### Update the App

Install the new IPA over the existing app using the same signing account and bundle identifier to keep your saves and resources. Resources usually do not need to be imported again, except when the build moves to a new game version: then convert resources from the new game files and replace the `SilksongResources-v1` folder.

Changing the signing account or bundle identifier may prevent an update from replacing the existing app. Back up your saves and resources first, then transfer them manually if a fresh installation is needed.

**Do not uninstall the app before updating. Uninstalling deletes its game resources and saves.**

## Support and Testing

Current release: **1.1.0 / build 43 test version**.

| Item | Current scope |
| --- | --- |
| Game files | Steam macOS release 1.1.33404; Hollow Knight 1.5.12620 (experimental) |
| Build environment | Apple Silicon or Intel Mac, Unity 6000.0.61f1, Python 3.12, Xcode |
| System requirements | Minimum build target: iOS / iPadOS 15.0 |
| Tested devices | iPad Pro 12.9-inch (3rd generation, A12X) |
| Controls | On-screen touch controls, external keyboard, or controller, with mouse button binding |

Before using a mouse, turn off **Settings → Accessibility → Touch → AssistiveTouch** on your iPad to prevent left clicks from being converted into screen taps.

## Release Notes

### 1.1.0

- `build_silksong.sh` installs Unity and iOS Build Support with the standalone Unity CLI, because Unity Hub 4 no longer installs Editors from its command line. A failed install now asks for `Unity.app` instead of stopping.
- Diagnostic Logs, Show Startup Details and Check Resources on Next Launch can now be switched in the touch controls' Options panel too, for installs such as LiveContainer where iPadOS Settings can't show the app.
- `build_hollow_knight.sh` builds the original Hollow Knight (experimental, game 1.5.12620); see "Hollow Knight (experimental)".
- A DualShock 4 connected by USB cable is now recognized as a PlayStation controller, as over Bluetooth: PlayStation button icons, and the touchpad opens the inventory. iPadOS names it "Wireless Controller" over USB, so Unity treated it as a generic gamepad (Xbox icons, inventory on Share).

### 1.0.0

- Updated for game patch 1.1.33404. Resource packs from 1.1.33339 are not compatible; convert resources again and replace `SilksongResources-v1`.
- Fixed black screens instead of cutscenes (such as Bellway travel). Since game release 1.1.33339 the cutscenes are separate video files instead of resource bundles; they are now included in the app rather than the resource pack, which makes the IPA about 225 MB larger.
- The Performance Overlay now shows only frame rate and memory use (used / limit), replacing the Metal HUD's frame time, GPU time and graph. It can be switched in the touch controls' Options panel without restarting.
- Unused assets are unloaded when iOS warns about low memory, in addition to the game's own cleanup on scene changes.
- Diagnostic Logs record memory use at scene changes, every 10 seconds, and at each new high.
- Removed the global Animator rebinding workaround, which is no longer needed with Unity 6000.0.61f1 (as upstream did in their 0.9.0).

### 0.9.0

- Added on-screen touch controls, ported from hollow-games-ios-builder, with Menu/Play modes and a layout editor.
- Added support for building on Intel Macs.
- Updated for game release 1.1.33339 (built with Unity 6000.0.61f1). Resource packs from 1.0.30000 are not compatible; convert resources again and replace `SilksongResources-v1`.
- Fixed a crash when a controller's haptics engine stopped while rumble was being changed.

### 0.8.3

- Fixed Switch controller detection and Minus inventory input, with A to confirm and B to go back; original rebinding remains supported.
- Fixed mismatches between generic iOS controller controls and inventory bindings; narrowed name matching to reduce third-party misclassification.
- Corrected DualSense classification to PS5. Existing PS5 bindings are retained; a missing PS5 profile inherits the previous PS4 bindings.
- Existing resource packs remain compatible. Controller input paths passed replay tests on an iPad; physical Switch and third-party controllers still need testing.

### 0.8.2

- Lowered the minimum deployment target to iOS / iPadOS 15.0; reported working on 15.5. Existing resource packs remain compatible.

### 0.8.1

- Automatically requests a pause when switching apps or losing focus. The pause menu stays open on return until the player resumes manually.
- Repeated notifications do not resume gameplay; an existing pause menu or settings submenu stays open.

### 0.8.0

- Fixed DualSense (PS5) touchpad button press and release input, preserving the game's original input and button binding logic.

### 0.7.9

- Lowered the minimum deployment target to iOS / iPadOS 16.0.
- Added mouse menu clicks and in-game button binding.
- Fixed missed mouse button releases and unintended menu clicks after rebinding.
- Fixed the Chinese font used by the binding prompt.

### 0.7.4

- Fixed the brief white screen at startup.
- Added controller rumble support, preserving the original game's vibration toggle and intensity settings.

### 0.7.2

- Added a startup notice styled after the original game, with an option to go straight to the game on future launches.
- Uses the original app icon. The app name and startup UI support Simplified Chinese, Traditional Chinese, and English.
- Added system Settings options for the notice, resource checks, diagnostic logs, performance overlay, and startup details.

### Feedback

Include your device, OS and app versions, and steps to reproduce the issue. Attach diagnostic logs when needed.
