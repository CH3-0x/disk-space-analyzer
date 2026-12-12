# Disk Space Analyzer

English | [العربية](README.ar.md)

A desktop app for Windows and Linux that shows what is filling your drive, so you can decide what to delete.

![Screenshot](docs/screenshots/summary.png)

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Requirements](#requirements)
- [Installation](#installation)
- [How to use](#how-to-use)
- [Safety](#safety)
- [Privacy](#privacy)
- [For developers](#for-developers)
- [About this project](#about-this-project)
- [License](#license)

## Features

- Shows the largest files and folders, and a map of the drive.
- Expands any folder in the list with its arrow, to see the folders and files inside it.
- Suggests what can usually be removed: caches, crash reports, old installers in Downloads, developer leftovers and duplicate files.
- Explains each suggestion in plain words: what the files are and what happens if you delete them.
- Finds duplicate files by comparing their contents, not their names.
- Shows which folders grew since your last scan.
- On a whole drive, says how much used space the scan could not see and which protected folders it is in (restore points, the search index...), with a link to Windows' storage settings.
- Explains big system files when you pick them (hibernation file, virtual memory, WinSxS), and copies the steps to shrink a WSL or Docker disk.
- Select all with one button, or pick items one by one; nothing is selected for you.
- Moves files to the trash, or deletes them permanently.
- Works in English and Arabic, in a light or dark theme.
- The Windows app updates itself with one button, only when you ask.

## Screenshots

**Largest files.** The biggest files on the drive, with filters by type: video, images, archives and more.

![Largest files](docs/screenshots/files.png)

**Largest folders.** Press the arrow next to a folder to see what is inside it, without leaving the list.

![Largest folders](docs/screenshots/folders.png)

**Space map.** Every folder and file is a box, sized by the space it takes, so the big ones stand out at once.

![Space map](docs/screenshots/space-map.png)

**Duplicate files.** Files with exactly the same content. The original, marked with a star, is never ticked.

![Duplicate files](docs/screenshots/duplicates.png)

**A suggestion explained.** Each suggestion says what the files are, what happens if you delete them, and a tip.

![A suggestion explained](docs/screenshots/explanation.png)

## Requirements

- Windows 10 or 11, or Linux with a desktop.
- Python 3.10 or newer, except for the ready-made Windows version.

## Installation

### Windows: ready to run

1. Download the file whose name ends in windows.zip from the [latest release](https://github.com/CH3-0x/disk-space-analyzer/releases/latest).
2. Extract it, open the DiskSpaceAnalyzer folder, and run DiskSpaceAnalyzer.exe. Nothing else needs to be installed.
3. The first time, Windows may show "Windows protected your PC", because the app is free and not signed with a paid certificate. Press "More info", then "Run anyway". Do this only for the file from the releases page linked above.

### Windows: from the source code

1. Install Python, download the project (on its GitHub page press Code, then Download ZIP) and extract it.
2. Open the extracted folder, then open PowerShell in it.
3. Install the libraries the app needs:

   ```
   pip install -r requirements.txt
   ```

4. Start the app:

   ```
   python disk_analyzer.py
   ```

### Linux

1. Download the project (on its GitHub page press Code, then Download ZIP) and extract it.
2. Install Tk and Python's virtual environment support. On Ubuntu, Debian and Mint:

   ```
   sudo apt install python3-tk python3-venv
   ```

   On Fedora install python3-tkinter, and on Arch install tk.

3. Open a terminal in the extracted folder and install the libraries:

   ```
   python3 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   ```

4. Start the app:

   ```
   python disk_analyzer.py
   ```

   Next time, run `. .venv/bin/activate` in the folder first, then start the app.

## How to use

1. Choose a drive or folder and press "Start scan".
2. On the "Free up space" screen, tick the groups you want and press "Clean up selected". Press "Show" next to a group to see its files first.
3. To choose file by file, open "Largest files" or a suggestion in the sidebar, tick the files, then press "Move to trash" or "Delete permanently".

## Safety

- Nothing is ticked for you: you choose everything that gets deleted.
- System files can't be selected. Files that belong to installed programs need an extra confirmation.
- Before deleting, the app lists what will go and names any running program that is using the files.
- Every item is checked again just before it is deleted. Anything that changed since the scan is skipped.
- When removing duplicates, one copy is always kept.
- Cache folders keep anything used in the last day; the Temp folder keeps the last 7 days.
- If Windows Security's controlled folder access is on, nothing in the folders it protects is suggested, and the app tells you before trying to delete there.
- Moving to the trash frees no space until you empty the trash.
- On Linux, run the app as your normal user, not with sudo.

## Privacy

The app works offline and sends nothing anywhere. Only when you press the Check for updates button at the bottom of the side bar does it ask GitHub for the latest version number. If there is a newer one, the Windows app asks before downloading it, checks that the file matches the published one, and then installs it in place. It keeps your settings and your last scan on your computer:

- Windows: %APPDATA%\DiskSpaceAnalyzer
- Linux: ~/.config/DiskSpaceAnalyzer

You can delete that folder at any time.

## For developers

The tests check that the app still deletes only what it should after a change. How to run them and what each one checks: [tests/README.md](tests/README.md).

## About this project

This tool was built with the help of AI (Claude by Anthropic). I tested it myself and adjusted parts of it along the way. It also comes with automated tests that check it only deletes what it should. If you find a problem, please open an issue.

## License

[MIT](LICENSE)
