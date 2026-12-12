#!/usr/bin/env python3
from __future__ import annotations

import csv
import functools
import hashlib
import heapq
import json
import locale
import os
import queue
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
import zipfile
import tkinter.font as tkfont
from collections import namedtuple
from types import SimpleNamespace
from tkinter import filedialog, messagebox, ttk

try:
    import customtkinter as ctk
except ImportError:
    sys.exit("customtkinter is not installed. Run:  pip install -r requirements.txt")

try:
    from send2trash import send2trash
except ImportError:
    send2trash = None


APP_NAME = "DiskSpaceAnalyzer"
APP_VERSION = "1.3.0"
RELEASES_API = "https://api.github.com/repos/CH3-0x/disk-space-analyzer/releases/latest"
RELEASES_PAGE = "https://github.com/CH3-0x/disk-space-analyzer/releases/latest"
RELEASES_DOWNLOAD = "https://github.com/CH3-0x/disk-space-analyzer/releases/download/"

MB = 1024 ** 2
GB = 1024 ** 3
DAY = 86400

TOP_N = 100
KEEP_N = 300
UI_POLL_MS = 100
PROGRESS_INTERVAL = 0.15
SNAPSHOT_INTERVAL = 1.5

NODE_MIN = 1 * MB
MAX_CHILDREN = 80
DUP_MIN = 5 * MB
# Windows keeps one copy of most of its own files in two places (hard links). On NTFS the folder listing gives each
# file's ID (see _WinDir), whose low 48 bits are the file's place in the drive's file table: one bit per place
# marks the files already counted (about 0.3 MB for 2 million files; a set of IDs took 125 MB).
RECORD_MASK, RECORD_MAX = (1 << 48) - 1, 1 << 34
DUP_ROWS_MAX = 600
REAL_DATES = 347155200  # 1981-01-01: earlier dates are placeholders (zip files and some programs write 1 Jan 1980)
UNSEEN_MIN = 1 * GB  # a whole-drive scan mentions used space it could not see from this much
OLD_FILE_MIN = 100 * MB
OLD_FILE_AGE = 730 * DAY
STALE_MIN = 1 * GB
STALE_AGE = 365 * DAY
LOG_MIN = 50 * MB
HISTORY_MIN = 100 * MB
GROWTH_MIN = 50 * MB

IS_WIN = sys.platform.startswith("win")

FONT_FAMILY = "Segoe UI" if IS_WIN else "DejaVu Sans"

# junctions are skipped: they would double-count or loop
_REPARSE_TAG_MOUNT_POINT = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
_REPARSE_TAG_SYMLINK = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
_ATTR_SPARSE_OR_COMPRESSED = 0x200 | 0x800
# cloud placeholders are never read: reading would trigger a download
_ATTR_CLOUD_PLACEHOLDER = 0x1000 | 0x40000 | 0x400000


STRINGS: dict[str, tuple[str, str]] = {
    "app_title": ("محلل مساحة التخزين", "Disk Space Analyzer"),
    "scope": ("نطاق الفحص (المتاح / الإجمالي)", "Scan target (free / total)"),
    "nav_suggestions": ("اقتراحات", "Suggestions"),
    "bar_used": ("مستخدم {size}", "Used {size}"),
    "bar_clean": ("يمكن توفيره {size}", "Can free {size}"),
    "bar_free": ("متاح {size}", "Free {size}"),
    "bar_unseen": ("لم يتمكن الفحص من رؤية {size} من المساحة المستخدمة، مثل ملفات النظام المحمية ونقاط الاستعادة",
                   "The scan could not see {size} of the used space, such as protected system files and restore points"),
    "bar_unseen_linux": ("لم يتمكن الفحص من رؤية {size} من المساحة المستخدمة، مثل الملفات التي لا يقرؤها إلا المدير",
                         "The scan could not see {size} of the used space, such as files only an administrator can read"),
    "bar_unseen_link": ("اعرف ما هي في إعدادات التخزين", "See what it is in Windows storage settings"),
    "locked_head": ("أين قد تكون هذه المساحة", "Where this space may be"),
    "locked_restore_t": ("نقاط الاستعادة", "Restore points"),
    "locked_restore_d": ("نسخ تعيد الجهاز لحالة سابقة، قلّل مساحتها من حماية النظام في قائمة ابدأ",
                         "Copies to roll Windows back. Limit their space in System protection (search Start)"),
    "locked_search_t": ("فهرس البحث", "Search index"),
    "locked_search_d": ("يسرّع البحث في ملفاتك، ويصغر إذا قلّلت الأماكن في «خيارات الفهرسة»",
                        "Speeds up searching your files. Index fewer places in Indexing Options to shrink it"),
    "locked_apps_t": ("تطبيقات المتجر", "Microsoft Store apps"),
    "locked_apps_d": ("برامج مثبتة من المتجر، احذف ما لا تستخدمه من الإعدادات ← التطبيقات",
                      "Apps installed from the Store. Remove unused ones in Settings → Apps"),
    "locked_services_t": ("ملفات خدمات ويندوز", "Windows services' files"),
    "locked_services_d": ("منها ملفات تحديثات مشتركة، تُمسح من الإعدادات ← التخزين ← الملفات المؤقتة",
                          "Includes shared update files. Clear them in Settings → Storage → Temporary files"),
    "locked_wer_t": ("تقارير أعطال قديمة", "Old crash reports"),
    "locked_wer_d": ("سجلات برامج توقفت فجأة، تُمسح من الإعدادات ← التخزين ← الملفات المؤقتة",
                     "Logs of programs that crashed. Clear them in Settings → Storage → Temporary files"),
    "locked_bin_t": ("سلة محذوفات لا تخص حسابك", "Recycle Bins that aren't yours"),
    "locked_bin_d": ("لويندوز نفسه أو لحسابات أخرى أو محذوفة، وغالباً صغيرة",
                     "Windows' own, or other or deleted accounts'. Usually small"),
    "locked_users_t": ("مجلدات حسابات غير حسابك", "Folders of other accounts"),
    "locked_users_d": ("غالباً حسابات ينشئها ويندوز لخدماته، أو حساب شخص آخر على الجهاز",
                       "Usually accounts Windows makes for its services, or someone else's account on this PC"),
    "locked_recovery_t": ("أدوات استرداد ويندوز", "Windows recovery tools"),
    "locked_recovery_d": ("يُصلح بها ويندوز نفسه عند الأعطال", "Windows uses them to repair itself"),
    "locked_more": ("و{n} من المجلدات الأخرى لم يستطع الفحص فتحها", "And {n} more folders the scan could not open"),
    "locked_count": ("{n} من المجلدات لم يستطع الفحص فتحها", "The scan could not open {n} folders"),
    "browse": ("اختيار مجلد", "Browse…"),
    "start": ("بدء الفحص", "Start scan"),
    "stop": ("إيقاف", "Stop"),
    "view_files": ("أكبر الملفات", "Largest files"),
    "view_folders": ("أكبر المجلدات", "Largest folders"),
    "view_map": ("خريطة المساحة", "Space map"),
    "view_dups": ("المكررات", "Duplicates"),
    "cat_all": ("الكل", "All"),
    "cat_video": ("فيديو", "Video"),
    "cat_image": ("صور", "Images"),
    "cat_archive": ("مضغوطة", "Archives"),
    "cat_program": ("برامج", "Programs"),
    "cat_audio": ("صوت", "Audio"),
    "cat_document": ("مستندات", "Documents"),
    "cat_file": ("ملف", "File"),
    "legend_folders": ("مجلدات", "Folders"),
    "dark_mode": ("الوضع الليلي", "Dark mode"),
    "search_ph": ("بحث بالاسم أو المسار", "Search by name or path…"),
    "search_none": ("لا شيء في هذه الصفحة يطابق «{q}»", "Nothing on this page matches “{q}”"),
    "export": ("⤓  تصدير CSV", "⤓  Export CSV"),
    "menu_updates": ("التحقق من وجود تحديث", "Check for updates"),
    "upd_title": ("التحديثات", "Updates"),
    "upd_checking": ("جارٍ التحقق…", "Checking…"),
    "upd_latest": ("لديك أحدث إصدار ({current}).", "You have the latest version ({current})."),
    "upd_new_auto": ("يتوفر إصدار جديد: {new}\nالإصدار الحالي لديك: {current}\n\nهل تريد تنزيله وتثبيته الآن؟ ({size})",
                     "A new version is available: {new}\nYour version: {current}\n\nDownload and install it now? ({size})"),
    "upd_downloading": ("جارٍ تنزيل التحديث… {pct}%", "Downloading the update… {pct}%"),
    "upd_installing": ("جارٍ تثبيت التحديث…", "Installing the update…"),
    "upd_done": ("تم اكتمال التحديث بنجاح", "The update completed successfully"),
    "upd_done_hint": ("أعد تشغيل البرنامج لاستخدام الإصدار {new}.", "Restart the app to use version {new}."),
    "upd_restart": ("إعادة تشغيل البرنامج", "Restart the app"),
    "upd_later": ("لاحقاً", "Later"),
    "status_upd_done": ("تم التحديث إلى الإصدار {new}. أعد تشغيل البرنامج لاستخدامه.",
                        "Updated to version {new}. Restart the app to use it."),
    "status_upd_failed": ("لم يكتمل التحديث، ولم يتغير شيء.", "The update did not complete; nothing was changed."),
    "upd_not_done": ("لم يكتمل التحديث، ولم يتغير شيء في البرنامج.\n{reason}\n\nهل تريد فتح صفحة التنزيل لتحديثه يدوياً؟",
                     "The update did not complete, and nothing in the app was changed.\n{reason}\n\n"
                     "Open the download page to update it by hand?"),
    "upd_err_net": ("انقطع الاتصال أثناء التنزيل.", "The connection was lost during the download."),
    "upd_err_hash": ("الملف الذي تم تنزيله لا يطابق الأصل المنشور.", "The downloaded file does not match the published one."),
    "upd_err_bad": ("ملف التحديث غير صالح.", "The update file is not valid."),
    "upd_err_write": ("لا يمكن الكتابة في مجلد البرنامج.", "The app's folder cannot be written to."),
    "upd_err_space": ("لا توجد مساحة كافية على القرص.", "There is not enough free space on the disk."),
    "upd_err_files": ("تعذّر استبدال ملفات البرنامج.", "The app's files could not be replaced."),
    "upd_busy_close": ("يجري تحديث البرنامج الآن. إن أغلقته سيتوقف التحديث ويبقى الإصدار الحالي كما هو.\n\nهل تريد الإغلاق؟",
                       "The app is being updated. Closing it stops the update and keeps the current version as it is.\n\n"
                       "Close anyway?"),
    "upd_new": ("يتوفر إصدار جديد: {new}\nالإصدار الحالي لديك: {current}\n\nهل تريد فتح صفحة التنزيل؟",
                "A new version is available: {new}\nYour version: {current}\n\nOpen the download page?"),
    "upd_failed": ("تعذّر التحقق من التحديثات. تأكد من اتصالك بالإنترنت وحاول مرة أخرى.",
                   "Could not check for updates. Check your internet connection and try again."),
    "status_idle": ("اختر قرصاً أو مجلداً ثم اضغط «بدء الفحص».",
                    "Pick a drive or folder, then press “Start scan”."),
    "status_scanning": ("جارٍ الفحص: {path}", "Scanning: {path}"),
    "status_progress": ("{pct}الملفات: {files}  •  المجلدات: {dirs}  •  السرعة: {speed} ملف/ث  •  تم تخطي: {errors}"
                        "     ←  {path}",
                        "{pct}Files: {files}  •  Folders: {dirs}  •  Speed: {speed} files/s  •  Skipped: {errors}"
                        "     →  {path}"),
    "status_stopping": ("جارٍ الإيقاف...", "Stopping…"),
    "status_done": ("✔ اكتمل الفحص خلال {secs} ثانية  •  {files} ملف في {dirs} مجلد  •  تم تخطي {errors} عنصر "
                    "بسبب الصلاحيات أو الاستخدام",
                    "✔ Scan finished in {secs}s  •  {files} files in {dirs} folders  •  {errors} items skipped "
                    "(permissions / in use)"),
    "status_stopped": ("تم إيقاف الفحص (نتائج جزئية) خلال {secs} ثانية  •  {files} ملف في {dirs} مجلد",
                       "Scan stopped (partial results) after {secs}s  •  {files} files in {dirs} folders"),
    "status_error": ("خطأ: {msg}", "Error: {msg}"),
    "status_checking_use": ("جارٍ التحقق من البرامج التي تستخدم هذه الملفات", "Checking which programs use these files…"),
    "status_inuse_cancel": ("لم يُحذف شيء. أغلق البرامج المذكورة ثم أعد المحاولة",
                            "Nothing was deleted. Close the programs listed, then try again."),
    "dlg_inuse_title": ("ملفات مستخدمة الآن", "Files in use"),
    "dlg_inuse_msg": ("هذه البرامج تستخدم الآن بعض ما اخترت حذفه:\n\n{apps}\n\n"
                      "الأفضل أن تغلقها أولاً ثم تعيد المحاولة. إن تابعت الآن فلن تُحذف الملفات المستخدمة، "
                      "وقد يتصرف البرنامج بشكل غير متوقع حتى تعيد تشغيله.\n\nهل تريد المتابعة على أي حال؟",
                      "These programs are using some of what you chose to delete:\n\n{apps}\n\n"
                      "It is best to close them first, then try again. If you continue now, files in use "
                      "will not be deleted, and the program may misbehave until you restart it.\n\n"
                      "Continue anyway?"),
    "dlg_inuse_msg_linux": ("هذه البرامج تستخدم الآن بعض ما اخترت حذفه:\n\n{apps}\n\n"
                           "الأفضل أن تغلقها أولاً ثم تعيد المحاولة. إن تابعت الآن فستُحذف الملفات، لكن المساحة "
                           "لن تعود حتى تُغلق هذه البرامج، وقد يتصرف البرنامج بشكل غير متوقع حتى تعيد تشغيله."
                           "\n\nهل تريد المتابعة على أي حال؟",
                           "These programs are using some of what you chose to delete:\n\n{apps}\n\n"
                           "It is best to close them first, then try again. If you continue now, the files are "
                           "deleted, but the space only comes back once these programs are closed, and a program "
                           "may misbehave until you restart it.\n\nContinue anyway?"),
    "status_busy": ("انتظر حتى تنتهي العملية الحالية.", "Please wait for the current operation to finish."),
    "status_deleting": ("جارٍ الحذف {i}/{n}  ←  {path}", "Deleting {i}/{n}  →  {path}"),
    "status_deleted": ("✔ {method}: {n} عنصر  •  وُفّر {size}{failed}", "✔ {method}: {n} items  •  {size} freed{failed}"),
    "status_failed": ("  •  تعذّر {n}", "  •  {n} failed"),
    "status_trashed": ("✔ نُقل {n} عنصر إلى سلة المهملات ({size}). أفرغ السلة لتستعيد المساحة{failed}",
                       "✔ Moved {n} items to the trash ({size}). Empty the trash to get the space back{failed}"),
    "method_perm": ("حُذف نهائياً", "Permanently deleted"),
    "status_copied": ("تم نسخ المسار: {path}", "Path copied: {path}"),
    "status_blocked": ("{mark} {reason} — محمي من الحذف: {name}", "{mark} {name} is protected: {reason}"),
    "status_hashing": ("جارٍ البحث عن المكررات: {i}/{n} ملف  •  {stage}",
                       "Looking for duplicates: {i}/{n} files  •  {stage}"),
    "stage_quick": ("مقارنة سريعة", "quick check"),
    "stage_full": ("مقارنة كاملة بالبصمة", "full hash compare"),
    "status_dups_done": ("✔ وُجدت {groups} مجموعة مكررة  •  يمكن توفير {size}",
                         "✔ Found {groups} duplicate groups  •  {size} can be reclaimed"),
    "status_dups_stopped": ("تم إيقاف البحث عن المكررات (نتائج جزئية)", "Duplicate search stopped (partial results)"),
    "status_dups_none": ("لم يتم العثور على ملفات مكررة أكبر من {min}.", "No duplicate files larger than {min} were found."),
    "status_smart": ("تم تحديد {n} نسخة مكررة مع الإبقاء على الأصل ★ في كل مجموعة",
                     "Selected {n} copies — the original ★ in every group is kept"),
    "status_exported": ("✔ تم التصدير: {path}", "✔ Exported: {path}"),
    "stat_scanned": ("إجمالي المساحة المفحوصة", "Total scanned"),
    "stat_files": ("عدد الملفات المفحوصة", "Files scanned"),
    "stat_selected": ("المحدد حالياً", "Selected"),
    "stat_freed": ("تم تنظيفه", "Cleaned up"),
    "items_fmt": ("{size}  •  {n} عنصر", "{size}  •  {n} items"),
    "btn_perm": ("حذف نهائي", "Delete permanently"),
    "btn_trash": ("نقل إلى سلة المهملات", "Move to trash"),
    "btn_clear": ("إلغاء التحديد", "Clear selection"),
    "btn_check_all": ("تحديد كل الظاهر", "Select all visible"),
    "btn_select_all": ("تحديد الكل", "Select all"),
    "btn_unselect_all": ("إلغاء تحديد الكل", "Unselect all"),
    "btn_smart": ("تحديد ذكي للمكررات", "Smart-select duplicates"),
    "col_name": ("الاسم", "Name"),
    "col_size": ("الحجم", "Size"),
    "col_type": ("النوع", "Type"),
    "col_files": ("عدد الملفات", "Files"),
    "col_group": ("المجموعة", "Group"),
    "col_change": ("الزيادة", "Growth"),
    "col_modified": ("آخر تعديل", "Modified"),
    "col_path": ("المسار الكامل", "Full path"),
    "csv_bytes": ("الحجم بالبايت", "Size (bytes)"),
    "ctx_open": ("فتح موقع الملف", "Show in folder"),
    "ctx_toggle": ("تحديد / إلغاء تحديد", "Check / uncheck"),
    "ctx_copy": ("نسخ المسار", "Copy path"),
    "ctx_trash": ("نقل إلى سلة المهملات", "Move to trash"),
    "ctx_perm": ("حذف نهائي", "Delete permanently"),
    "dlg_invalid_title": ("مسار غير صالح", "Invalid path"),
    "dlg_invalid_msg": ("المسار المحدد غير موجود أو ليس مجلداً.", "The selected path does not exist or is not a folder."),
    "dlg_scan_error_title": ("خطأ في الفحص", "Scan error"),
    "err_open_root": ("تعذّر فتح المسار المحدد (صلاحيات غير كافية أو المسار غير موجود).",
                      "Could not open the selected path (insufficient permissions or it does not exist)."),
    "dlg_failed_title": ("تعذّر حذف بعض العناصر", "Some items could not be deleted"),
    "dlg_failed_msg": ("تمت معالجة {ok} عنصر، وتعذّر حذف {n}:\n\n{lines}{more}",
                       "{ok} items processed, {n} could not be fully deleted:\n\n{lines}{more}"),
    "dlg_more": ("\n... و {n} عنصر آخر", "\n… and {n} more"),
    "dlg_open_title": ("فتح موقع الملف", "Show in folder"),
    "dlg_pick_row": ("اختر صفاً أو مربعاً أولاً.", "Select a row or a tile first."),
    "dlg_missing": ("لم يعد هذا العنصر موجوداً.", "This item no longer exists."),
    "dlg_open_fail": ("تعذّر فتح مستكشف الملفات:\n{err}", "Could not open the file manager:\n{err}"),
    "dlg_nothing_title": ("لا يوجد تحديد", "Nothing selected"),
    "dlg_nothing_msg": ("حدد العناصر المراد حذفها بالنقر على عمود ✓.", "Check the items to delete by clicking the ✓ column."),
    "dlg_lib_title": ("مكتبة ناقصة", "Missing library"),
    "dlg_lib_msg": ("ثبّت مكتبة send2trash:\npip install send2trash", "Install send2trash:\npip install send2trash"),
    "dlg_blocked_title": ("عناصر نظام محمية", "Protected system items"),
    "dlg_blocked_msg": ("تم استبعاد {n} عنصر لأنها محمية:\n\n{lines}", "{n} protected items were excluded:\n\n{lines}"),
    "dlg_cfa_title": ("حماية المجلدات في Windows", "Windows folder protection"),
    "dlg_cfa_msg": ("{n} من العناصر المحددة داخل مجلدات تحميها ميزة «الوصول المتحكم فيه إلى المجلدات» في أمان Windows:\n\n"
                    "{lines}\n\nسيمنع Windows حذفها ويُظهر تنبيهاً، إلا إذا سمحت لهذا البرنامج من: أمان Windows ← "
                    "الحماية من الفيروسات والمخاطر ← الحماية من برامج الفدية ← السماح لتطبيق.\n"
                    "ويمكنك دائماً حذفها بنفسك من مستكشف الملفات.\n\n"
                    "هل تحاول حذفها رغم ذلك؟ اختر «لا» لتخطيها وحذف الباقي.",
                    "{n} of the selected items are in folders that Windows Security protects with Controlled folder "
                    "access:\n\n{lines}\n\nWindows will block deleting them and show a notice, unless you allowed this "
                    "app in Windows Security > Virus & threat protection > Ransomware protection > Allow an app.\n"
                    "You can always delete them yourself in File Explorer.\n\n"
                    "Try to delete them anyway? Choose No to skip them and delete the rest."),
    "dlg_sensitive_title": ("⚠ تحذير شديد — ملفات حساسة", "⚠ Warning — sensitive items"),
    "dlg_sensitive_msg": ("{n} من العناصر المحددة موجودة داخل مجلدات برامج أو إعدادات النظام:\n\n{lines}\n\n"
                          "قد يؤدي حذفها إلى تعطّل برامج مثبتة أو فقدان إعداداتها.\nهل أنت متأكد تماماً من المتابعة؟",
                          "{n} of the selected items are inside program or system-settings folders:\n\n{lines}\n\n"
                          "Deleting them may break installed apps or lose their settings.\nAre you absolutely sure?"),
    "what_items": ("{n} عنصر", "{n} items"),
    "what_dirs": (" منها {n} مجلد", " ({n} folders)"),
    "dlg_perm_title": ("⚠ تأكيد الحذف النهائي", "⚠ Confirm permanent deletion"),
    "dlg_perm_msg": ("سيتم حذف {what} نهائياً.\nالحجم الإجمالي: {size}{lines}\n\n"
                     "⚠ لا يمكن التراجع عن هذه العملية ولن تمر الملفات بسلة المهملات!{clean}\n\nهل تريد المتابعة؟",
                     "{what} will be permanently deleted.\nTotal size: {size}{lines}\n\n"
                     "⚠ This cannot be undone — the files will NOT go to the trash!{clean}\n\nContinue?"),
    "dlg_trash_title": ("نقل إلى سلة المهملات", "Move to trash"),
    "dlg_trash_msg": ("سيتم نقل {what} إلى سلة المهملات.\nالحجم الإجمالي: {size}{lines}{clean}\n\n"
                      "يمكنك استعادتها لاحقاً من سلة المهملات. متابعة؟",
                      "{what} will be moved to the trash.\nTotal size: {size}{lines}{clean}\n\n"
                      "You can restore them later from the trash. Continue?"),
    "dlg_lastcopy_title": ("تم الإبقاء على النسخة الأصلية", "Original kept"),
    "dlg_lastcopy_msg": ("كانت كل نسخ {n} ملف مكرر محددة للحذف، فلن يبقى منها أي نسخة.\n"
                         "تم استثناء النسخة الأصلية ★ من الحذف:\n\n{lines}",
                         "Every copy of {n} duplicate file(s) was selected, which would leave no copy at all.\n"
                         "The original ★ has been kept:\n\n{lines}"),
    "dlg_notrash_title": ("⚠ قد لا تتوفر سلة المهملات", "⚠ The Recycle Bin may not be available"),
    "dlg_notrash_msg": ("{n} من العناصر موجودة على قرص شبكي أو قابل للإزالة، أو أكبر من سعة سلة المهملات:\n\n{lines}\n\n"
                        "قد يحذفها النظام نهائياً بدل نقلها إلى السلة، ولن تتمكن من استعادتها.\nهل تريد المتابعة؟",
                        "{n} of the items are on a network or removable drive, or are larger than the Recycle Bin:\n\n"
                        "{lines}\n\nThe system may delete them permanently instead of moving them to the bin, "
                        "and you won't be able to restore them.\nContinue anyway?"),
    "dlg_clean_note": ("\n\nملاحظة: مجلدات الذاكرة المؤقتة سيتم تفريغ محتواها فقط مع الإبقاء على المجلد نفسه.",
                       "\n\nNote: cache / temp folders are emptied — the folders themselves are kept."),
    "dlg_busy_title": ("عملية جارية", "Operation in progress"),
    "dlg_busy_msg": ("توجد عملية حذف قيد التنفيذ. إن خرجت الآن فستتوقف في منتصفها، وقد يبقى جزء مما اخترته. "
                     "هل تريد الخروج على أي حال؟",
                     "A deletion is in progress. If you quit now it stops partway, and part of what you chose may "
                     "be left. Quit anyway?"),
    "dlg_list_more": ("… و{n} غيرها", "… and {n} more"),
    "dlg_hidden_note": ("\n\nمنها {n} غير ظاهرة في القائمة الحالية (حُددت في شاشة أخرى أو أخفاها البحث أو الفلتر).",
                        "\n\n{n} of them are not in the list on screen (ticked on another screen, or hidden by "
                        "the search or a filter)."),
    "dlg_export_title": ("تصدير التقرير", "Export report"),
    "dlg_export_empty": ("لا توجد نتائج لتصديرها.", "There are no results to export."),
    "dlg_export_fail": ("تعذّر حفظ الملف:\n{err}", "Could not save the file:\n{err}"),
    "err_in_use": ("الملف قيد الاستخدام أو لا توجد صلاحية كافية", "File is in use or access is denied"),
    "err_changed": ("تغيّر منذ الفحص، لم يُحذف", "Changed since the scan, not deleted"),
    "err_odd_name": ("اسم ينتهي بنقطة أو مسافة لا يتعامل معه Windows بأمان، لم يُحذف",
                     "A name ending in a dot or space can't be handled safely on Windows, not deleted"),
    "dlg_stale_title": ("تغيّرت ملفات مكررة", "Duplicates changed"),
    "dlg_stale_msg": ("تغيّرت {n} من الملفات المكررة منذ البحث عن المكررات، لذلك لن تُحذف:\n\n{lines}\n\nابحث عن المكررات مرة أخرى.",
                      "{n} duplicate files changed since the duplicate check, so they will not be deleted:\n\n{lines}\n\nRun the duplicate check again."),
    "err_missing": ("لم يعد الملف موجوداً", "File no longer exists"),
    "err_cfa": ("منعته «حماية المجلدات» في أمان Windows", "Blocked by Windows Security's folder protection"),
    "err_partial": ("بعض الملفات قيد الاستخدام وتم تخطيها", "Some files are in use and were skipped"),
    "reason_root": ("جذر القرص بالكامل", "the entire drive root"),
    "reason_home": ("المجلد الشخصي للمستخدم بالكامل", "the entire user home folder"),
    "reason_system": ("ملف نظام محمي", "protected system file"),
    "reason_core": ("مجلد برامج/إعدادات أساسي بالكامل", "an entire core program / settings folder"),
    "reason_contains": ("يحتوي على ملفات نظام أو مجلدات أساسية", "contains system or core folders"),
    "reason_sensitive": ("داخل مجلد برامج/إعدادات حساس", "inside a program / settings folder"),
    "reason_profile": ("مجلد مستخدم آخر على هذا الجهاز", "another user's folder on this computer"),
    "reason_driver": ("ملف تعريف أو مكتبة نظام", "driver or system library"),
    "legend_block": ("محمي: ملف من النظام، حذفه قد يمنع الجهاز من العمل، لذلك لا يمكن تحديده",
                     "Protected: part of the system. Deleting it could stop your computer from working, so it can't be selected."),
    "legend_warn": ("حساس: تابع لبرنامج مثبت، حذفه قد يعطّل البرنامج أو يمسح إعداداته، ويمكنك حذفه بعد التأكيد",
                    "Sensitive: belongs to an installed program. Deleting it may break the program or erase its settings; you can still delete it after confirming."),
    "insights_empty": ("شغّل فحصاً لتحصل على اقتراحات تنظيف ذكية مخصصة لجهازك.",
                       "Run a scan to get smart, personalised clean-up suggestions."),
    "insights_wait": ("جارٍ الفحص... ستظهر الاقتراحات عند الانتهاء.", "Scanning… suggestions will appear when it finishes."),
    "ins_growth_t": ("الزيادة منذ آخر فحص", "Added since last scan"),
    "ins_growth_d": ("هذه المجلدات زادت بهذا الحجم منذ فحصك في {date}",
                     "These folders grew by this much since your scan on {date}"),
    "ins_cache_t": ("ذاكرة مؤقتة وملفات مؤقتة", "Caches & temp files"),
    "ins_cache_d": ("تعيدها البرامج عند الحاجة. يُفرَّغ المحتوى فقط ويبقى ما استُخدم في آخر يوم، وفي Temp آخر 7 أيام",
                    "Apps recreate them. Only the contents are emptied; anything used in the last day stays, "
                    "in Temp the last 7 days"),
    "ins_dev_t": ("مخلفات أدوات التطوير", "Developer leftovers"),
    "ins_dev_d": ("مجلدات تبعيات وذاكرة بناء يمكن إعادة توليدها بأمر واحد",
                  "node_modules, __pycache__, build caches — regenerated with one command"),
    "ins_dups_t": ("ملفات مكررة", "Duplicate files"),
    "ins_installers_t": ("ملفات تثبيت في التنزيلات", "Installers in Downloads"),
    "ins_installers_d": ("راجعها أولاً: بعضها قد يكون برنامجاً يعمل دون تثبيت أو صورة قرص تحتاجها",
                         "Check first: some may be programs that run without installing, or disk images you need"),
    "ins_stale_t": ("مجلدات منسية", "Forgotten folders"),
    "ins_stale_d": ("لم يتغير فيها أي ملف منذ أكثر من سنة — أرشفها أو انقلها",
                    "Nothing inside changed for over a year — archive or move them"),
    "ins_old_t": ("ملفات ضخمة قديمة", "Big old files"),
    "ins_old_d": ("لم تُعدَّل منذ أكثر من سنتين", "Not modified for more than two years"),
    "ins_dumps_t": ("ملفات أعطال وسجلات ضخمة", "Crash dumps & huge logs"),
    "ins_dumps_d": ("ملفات تشخيص لا يحتاجها أغلب المستخدمين", "Diagnostic files most people never need"),
    "items_fmt_1": ("{size}  •  عنصر واحد", "{size}  •  1 item"),
    "map_up": ("⬆  للأعلى", "⬆  Up"),
    "map_hint": ("انقر مرتين على مجلد للدخول  •  زر يمين للخيارات",
                 "Double-click a folder to zoom in  •  right-click for options"),
    "map_empty": ("شغّل فحصاً لعرض خريطة المساحة.", "Run a scan to see the space map."),
    "map_other": ("عناصر أصغر", "smaller items"),
    "map_info": ("{name}  •  {size}  •  {pct}٪ من المجلد الحالي", "{name}  •  {size}  •  {pct}% of current folder"),
    "view_summary": ("وفّر مساحة", "Free up space"),
    "cat_folder": ("مجلد", "Folder"),
    "btn_more": ("المزيد ▾", "More ▾"),
    "status_cached": ("نتائج آخر فحص بتاريخ {date}. اضغط «بدء الفحص» لتحديثها.",
                      "Showing the last scan from {date}. Press “Start scan” to refresh."),
    "sum_welcome": ("اضغط «بدء الفحص» بعد اختيار قرص أو مجلد من الأعلى",
                    "Pick a drive or folder above, then press “Start scan”."),
    "sum_scanning": ("جارٍ الفحص... ستظهر هنا اقتراحات التنظيف عند الانتهاء",
                     "Scanning… clean-up suggestions will appear here when it finishes."),
    "sum_headline": ("يمكنك توفير ما يصل إلى {size}", "You can free up to {size}"),
    "sum_nothing": ("لم نجد شيئاً واضحاً للتنظيف", "Nothing obvious to clean up"),
    "sum_nothing_sub": ("راجع «أكبر الملفات» لترى ما يشغل المساحة", "Check “Largest files” to see what takes the space."),
    "sum_sub": ("لم نحدد شيئاً نيابة عنك. اختر ما تريد ثم اضغط زر التنظيف وكل شيء يذهب إلى سلة المهملات",
                "Nothing is ticked for you. Pick what to remove, then press “Clean up”. Everything goes to the trash."),
    "sum_sub2": ("لست متأكداً؟ اضغط «عرض» لترى الملفات وشرحاً بسيطاً لما يحدث إذا حذفتها",
                 "Not sure? Press “Show” to see the files and a short note on what happens if you delete them"),
    "sum_safe": ("يمكن حذفه غالباً", "Usually fine to remove"),
    "sum_review": ("يستحق نظرة منك", "Worth a look"),
    "sum_review_sub": ("لن يُحذف شيء من هنا تلقائياً. اضغط «عرض» لترى الملفات وتقرر بنفسك",
                       "Nothing here is removed automatically. Press “Show” to see the files and decide."),
    "sum_clean": ("نظّف المحدد  ({size})", "Clean up selected  ({size})"),
    "sum_show": ("عرض", "Show"),
    "sum_find_dups": ("ابحث عن المكررات", "Find duplicates"),
    "sum_dups_d": ("النسخ الزائدة فقط، وتبقى النسخة الأصلية من كل ملف", "Extra copies only: the original of every file is kept"),
    "sum_dev_d": ("مجلدات يعيد المبرمج إنشاءها بأمر واحد، مثل node_modules", "Folders a developer can rebuild with one command, like node_modules"),
    "exp_what": ("ما هي؟", "What it is"),
    "exp_delete": ("إذا حذفتها", "If you delete it"),
    "exp_tip": ("نصيحة", "Tip"),
    "exp_cache_1": ("نسخ مؤقتة يصنعها كل برنامج ليعمل أسرع، وليست من ملفاتك الشخصية",
                    "Temporary copies a program keeps to work faster. They are not your personal files"),
    "exp_cache_2": ("يعيد البرنامج بناءها فيكون أبطأ أول مرة. يبقى ما استُخدم في آخر يوم، وفي Temp آخر 7 أيام، حتى لا نزعج برنامجاً يعمل",
                    "The program rebuilds them, so it is slower at first. Anything used in the last day stays (7 days in Temp), so nothing running is disturbed"),
    "exp_cache_3": ("كاش الألعاب قد يسبب تقطيعاً حتى يُبنى من جديد. أفضل مكسب هو كاش برامج لم تعد تستخدمها، وعمود «آخر تعديل» يساعدك على معرفتها",
                    "Game caches can cause stutter until they are rebuilt. The best gain is caches of programs you no longer use: check the Modified column"),
    "exp_dev_1": ("مجلدات يحمّلها أو يبنيها المبرمج لمشروعه، مثل node_modules و __pycache__",
                  "Folders a developer downloads or builds for a project, like node_modules and __pycache__"),
    "exp_dev_2": ("المشروع نفسه لا يتأثر، ويعيدها أمر واحد مثل npm install، لكنه يحتاج إنترنت ووقتاً",
                  "The project itself is not touched. One command like npm install brings them back, but it needs time and internet"),
    "exp_dev_3": ("احذفها من المشاريع القديمة التي لا تعمل عليها الآن",
                  "Remove them from old projects you are not working on"),
    "exp_installers_1": ("ملفات تثبيت برامج نزّلتها إلى مجلد التنزيلات",
                         "Setup files for programs, saved in your Downloads folder"),
    "exp_installers_2": ("البرامج المثبتة لا تتأثر. لكن بعض البرامج تعمل من ملفها مباشرة دون تثبيت، وحذف ملفها يحذفها",
                         "Installed programs keep working. But some programs run straight from their file, and deleting it removes them"),
    "exp_installers_3": ("يمكنك تنزيل أي منها مجدداً من موقع البرنامج عند الحاجة",
                         "You can download any of them again from the program's website"),
    "exp_dumps_1": ("ملفات تكتبها البرامج عند حدوث عطل، أو سجلات كبيرة لما تفعله",
                    "Files programs write when they crash, or large logs of what they do"),
    "exp_dumps_2": ("لا يتغير شيء في عمل البرامج أو الجهاز",
                    "Nothing changes in how your programs or computer work"),
    "exp_dumps_3": ("احتفظ بها فقط إن طلبها منك الدعم الفني لحل مشكلة",
                    "Keep them only if a support team asked you for them"),
    "exp_dups_1": ("ملفات محتواها متطابق تماماً، وليس اسمها فقط",
                   "Files whose contents are exactly the same, not just their names"),
    "exp_dups_2": ("تُحذف النسخ الزائدة فقط، وتبقى دائماً نسخة واحدة من كل ملف، وهي المعلّمة بنجمة",
                   "Only the extra copies go. One copy of every file always stays: the one with a star"),
    "exp_dups_3": ("إن كان برنامج يفتح الملف من مكان معين، فأبقِ النسخة الموجودة في ذلك المكان",
                   "If a program opens the file from a certain place, keep the copy in that place"),
    "exp_stale_1": ("مجلدات لم يتغير فيها أي ملف منذ أكثر من سنة",
                    "Folders where nothing has changed for over a year"),
    "exp_stale_2": ("قد تكون صوراً أو مستندات قديمة لكنها مهمة، لذلك لا تُحدد للحذف تلقائياً",
                    "They may hold old but important photos or documents, so they are never ticked for you"),
    "exp_stale_3": ("انقلها إلى قرص خارجي أو إلى السحابة بدلاً من حذفها",
                    "Move them to an external drive or the cloud instead of deleting them"),
    "exp_old_1": ("ملفات كبيرة لم تُعدَّل منذ أكثر من سنتين",
                  "Large files that have not been changed for more than two years"),
    "exp_old_2": ("قد تكون ملفات شخصية لا يمكن تعويضها",
                  "They may be personal files you can't get back"),
    "exp_old_3": ("افتح مكانها أولاً لتعرف ما هي، وانقل المهم منها إلى نسخة احتياطية",
                  "Open their location first to see what they are, and back up the ones that matter"),
    "exp_growth_1": ("مجلدات زاد حجمها بشكل واضح منذ فحصك في {date}",
                     "Folders that grew noticeably since your scan on {date}"),
    "exp_growth_2": ("المجلد نفسه قد يكون مهماً، والأهم أن تعرف سبب الزيادة",
                     "The folder itself may matter. What counts is finding out why it grew"),
    "exp_growth_3": ("افتح المجلد لترى ما الذي يكبر، فقد يكون برنامجاً يحفظ ملفات دون أن تنتبه",
                     "Open it to see what is growing: it may be a program quietly saving files"),
    "kf_windows_old_t": ("نسخة ويندوز السابقة", "Previous Windows installation"),
    "kf_windows_old_d": ("بقايا آخر ترقية، احذفها من «تنظيف القرص» بعد التأكد أن كل شيء يعمل",
                         "Left over from the last upgrade. Remove it with Disk Cleanup once everything works."),
    "kf_win_upgrade_t": ("ملفات ترقية ويندوز", "Windows upgrade files"),
    "kf_win_upgrade_d": ("ملفات مؤقتة من تحديث ويندوز، والطريقة المناسبة لحذفها هي «تنظيف القرص» في ويندوز",
                         "Temporary files from a Windows upgrade. Windows' Disk Cleanup is the proper way to remove them."),
    "kf_steam_t": ("ألعاب Steam", "Steam games"),
    "kf_steam_d": ("لحذف لعبة استخدم Steam نفسه حتى لا تبقى بقايا", "Uninstall games from inside Steam so nothing is left behind."),
    "kf_epic_t": ("ألعاب Epic", "Epic games"),
    "kf_epic_d": ("لحذف لعبة استخدم متجر Epic نفسه", "Uninstall games from the Epic Games Launcher."),
    "kf_xbox_t": ("ألعاب Xbox", "Xbox games"),
    "kf_xbox_d": ("احذفها من تطبيق Xbox أو من إعدادات التطبيقات", "Uninstall them from the Xbox app or Settings → Apps."),
    "kf_whatsapp_t": ("ملفات واتساب", "WhatsApp files"),
    "kf_whatsapp_d": ("صور وفيديوهات المحادثات، احذف ما لا تحتاجه من داخل واتساب",
                      "Photos and videos from your chats. Clear what you don't need from inside WhatsApp."),
    "kf_telegram_t": ("تنزيلات تيليجرام", "Telegram downloads"),
    "kf_telegram_d": ("ملفات حفظها تيليجرام من المحادثات، يمكنك حذف ما لا تحتاجه",
                      "Files Telegram saved from your chats. Delete what you don't need."),
    "kf_iphone_t": ("نسخ احتياطية للآيفون", "iPhone backups"),
    "kf_iphone_d": ("نسخ قديمة من هاتفك، احذف القديم منها من iTunes أو تطبيق أجهزة Apple",
                    "Backups of your phone. Remove old ones from iTunes or the Apple Devices app."),
    "kf_wsl_t": ("قرص لينكس WSL", "Linux (WSL) disk"),
    "kf_wsl_d": ("فيه نظام لينكس وملفاتك، لا تحذفه. ولا يصغر إلا بضغطه",
                 "Your Linux files. Don't delete it: it only shrinks when compacted."),
    "kf_docker_t": ("بيانات Docker", "Docker data"),
    "kf_docker_d": ("صور وحاويات Docker، نظّفها بالأمر docker system prune. ولا يصغر الملف إلا بضغطه",
                    "Images and containers: clean with docker system prune. The file shrinks once compacted."),
    "kf_hiberfil_t": ("ملف السبات", "Hibernation file"),
    "kf_hiberfil_d": ("للسبات والتشغيل السريع، لا تحذفه. الأمر powercfg /h /type reduced يصغّره ويوقف السبات",
                      "For hibernation and fast startup. Don't delete it. powercfg /h /type reduced shrinks it "
                      "(no hibernation)."),
    "kf_pagefile_t": ("الذاكرة الافتراضية", "Virtual memory"),
    "kf_pagefile_d": ("يستخدمه ويندوز ذاكرةً إضافية، لا تحذفه. يحدد ويندوز حجمه بنفسه، وهذا الأفضل عادةً",
                      "Windows uses it as extra memory. Don't delete it. Windows sets its size itself, "
                      "which is usually best."),
    "kf_winsxs_t": ("مخزن مكوّنات ويندوز", "Windows component store"),
    "kf_winsxs_d": ("مكوّنات ويندوز ونسخها للتحديثات، لا تحذف منها يدوياً. نظّفها من الإعدادات ← التخزين ← الملفات المؤقتة",
                    "Windows' components. Never delete by hand: use Settings → Storage → Temporary files."),
    "kf_win_installer_t": ("ذاكرة مثبّتات ويندوز", "Windows Installer cache"),
    "kf_win_installer_d": ("تحتاجها البرامج لتحديثها أو إزالتها، لا تحذف منها. لا توفر مايكروسوفت طريقة مدعومة لتنظيفها",
                           "Programs need these to update or uninstall. Don't delete them; Microsoft has no "
                           "supported cleanup."),
    "about_steps": ("نسخ خطوات التصغير", "Copy shrink steps"),
    "status_steps": ("نُسخت الخطوات، الصقها في ملف نصي واتبعها", "Steps copied. Paste them into a note and follow them."),
    "steps_wsl": (
        "تصغير قرص WSL للتوزيعة {name}\n{path}\n\n"
        "إن كان فيه عمل لا تريد خسارته، احفظ نسخة أولاً (تحتاج مساحة بحجم القرص تقريباً):\n"
        "  wsl --export {name} \"$env:USERPROFILE\\{name}-backup.tar\"\n\n"
        "1. داخل لينكس، أخبر القرص بالمساحة الفارغة:\n  sudo fstrim -av\n"
        "2. في PowerShell، أوقف WSL (احفظ عملك في لينكس قبلها):\n  wsl --shutdown\n"
        "3. في نافذة طرفية مفتوحة كمدير:\n  diskpart\n  select vdisk file=\"{path}\"\n  compact vdisk\n  exit\n",
        "Shrink the WSL disk of {name}\n{path}\n\n"
        "If it holds work you can't lose, back it up first (needs about as much free space as the disk):\n"
        "  wsl --export {name} \"$env:USERPROFILE\\{name}-backup.tar\"\n\n"
        "1. Inside Linux, tell the disk which space is free:\n  sudo fstrim -av\n"
        "2. In PowerShell, stop WSL (save your work in Linux first):\n  wsl --shutdown\n"
        "3. In a terminal opened as administrator:\n  diskpart\n  select vdisk file=\"{path}\"\n  compact vdisk\n  exit\n"),
    "steps_wsl_sparse": (
        "تصغير قرص WSL للتوزيعة {name}\n{path}\n\n"
        "هذا القرص مضبوط ليصغر وحده (sparse)، فيكفي:\n"
        "1. داخل لينكس، أخبر القرص بالمساحة الفارغة:\n  sudo fstrim -av\n"
        "2. في PowerShell، أوقف WSL (احفظ عملك في لينكس قبلها):\n  wsl --shutdown\n",
        "Shrink the WSL disk of {name}\n{path}\n\n"
        "This disk is set to shrink by itself (sparse), so this is enough:\n"
        "1. Inside Linux, tell the disk which space is free:\n  sudo fstrim -av\n"
        "2. In PowerShell, stop WSL (save your work in Linux first):\n  wsl --shutdown\n"),
    "steps_docker": (
        "تصغير قرص Docker\n{path}\n\n"
        "1. اعرض ما يشغل المساحة، ثم احذف غير المستخدم (يحذف الصور والحاويات غير المستخدمة، فراجع القائمة التي يعرضها):\n"
        "  docker system df\n  docker system prune\n"
        "2. أغلق Docker Desktop (قد تصغّر إصداراته الحديثة القرص وحدها عند الإغلاق)، ثم في PowerShell:\n  wsl --shutdown\n"
        "3. إن بقي كبيراً، في نافذة طرفية مفتوحة كمدير:\n  diskpart\n  select vdisk file=\"{path}\"\n  compact vdisk\n  exit\n",
        "Shrink Docker's disk\n{path}\n\n"
        "1. See what takes the space, then remove what is unused (this deletes unused images and containers, so check "
        "the list it shows):\n  docker system df\n  docker system prune\n"
        "2. Quit Docker Desktop (recent versions may shrink the disk by themselves when you quit), then in PowerShell:\n"
        "  wsl --shutdown\n"
        "3. If it is still big, in a terminal opened as administrator:\n  diskpart\n  select vdisk file=\"{path}\"\n"
        "  compact vdisk\n  exit\n"),
    "kf_vm_t": ("قرص جهاز وهمي", "Virtual machine disk"),
    "kf_vm_d": ("قرص لجهاز وهمي، احذفه من برنامج الأجهزة الوهمية إن لم تعد تحتاجه",
                "A virtual machine's disk. Remove the VM in its app if you no longer need it."),
    "kf_android_t": ("أدوات ومحاكيات أندرويد", "Android SDK and emulators"),
    "kf_android_d": ("احذف المحاكيات والإصدارات القديمة من داخل Android Studio",
                     "Remove old emulators and SDK versions from inside Android Studio."),
    "kf_cloud_t": ("مجلد متزامن مع السحابة", "Cloud-synced folder"),
    "kf_cloud_d": ("انتبه: حذف ملف من هنا يحذفه من السحابة أيضاً", "Careful: deleting a file here deletes it from the cloud too."),
    "kf_zoom_t": ("تسجيلات Zoom", "Zoom recordings"),
    "kf_zoom_d": ("تسجيلات اجتماعاتك، انقل المهم منها إلى مكان آخر قبل الحذف",
                  "Your meeting recordings. Move the important ones elsewhere before deleting."),
    "kf_captures_t": ("تسجيلات الشاشة والألعاب", "Screen and game recordings"),
    "kf_captures_d": ("مقاطع سجّلتها بشريط ألعاب Xbox، راجعها واحذف ما لا تحتاجه",
                      "Clips recorded with the Xbox Game Bar. Review them and delete what you don't need."),
    "kf_drivers_t": ("ملفات تثبيت التعريفات", "Driver setup files"),
    "kf_drivers_d": ("بقايا تثبيت تعريفات كرت الشاشة، لا يحتاجها التعريف عادةً بعد اكتمال تثبيته",
                     "Leftovers from installing graphics drivers. Usually not needed once the driver is installed."),
    "kf_downloads_t": ("التنزيلات", "Downloads"),
    "kf_downloads_d": ("كل ما نزّلته من الإنترنت، راجع الملفات القديمة واحذف ما لا تحتاجه",
                       "Everything you downloaded. Review old files and delete what you don't need."),
    "kf_ost_t": ("نسخة بريد Outlook", "Outlook mailbox copy"),
    "kf_ost_d": ("نسخة محلية من بريدك يعيد Outlook إنشاءها، لا تحذفها وهو مفتوح",
                 "A local copy of your mailbox that Outlook can rebuild. Don't delete it while Outlook is open."),
    "kf_pst_t": ("أرشيف بريد Outlook", "Outlook mail archive"),
    "kf_pst_d": ("قد يكون فيه بريدك القديم الوحيد، احتفظ بنسخة قبل حذفه",
                 "May hold your only copy of old emails. Back it up before deleting."),
    "kf_iso_t": ("ملف قرص ISO", "Disk image (ISO)"),
    "kf_iso_d": ("غالباً ملف تثبيت يمكنك تنزيله مجدداً عند الحاجة", "Usually an installer you can download again if needed."),
    "kf_adobe_t": ("ذاكرة Adobe المؤقتة", "Adobe media cache"),
    "kf_adobe_d": ("ملفات مؤقتة لبرامج Adobe، نظّفها من إعدادات البرنامج",
                   "Temporary files for Adobe apps; clear them from the app's preferences."),
}

LANG = "en"


def set_language(lang: str) -> None:
    global LANG
    LANG = "ar" if lang == "ar" else "en"


def t(key: str, **kwargs) -> str:
    pair = STRINGS.get(key)
    if pair is None:
        return key
    text = pair[0] if LANG == "ar" else pair[1]
    return text.format(**kwargs) if kwargs else text


def tn(key: str, n: int, **kwargs) -> str:
    """Translate with a singular variant (key + '_1') when n == 1."""
    if n == 1 and key + "_1" in STRINGS:
        return t(key + "_1", **kwargs)
    return t(key, n=f"{n:,}", **kwargs)


def is_rtl() -> bool:
    return LANG == "ar"


def detect_language() -> str:
    try:
        if IS_WIN:
            import ctypes
            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x01:
                return "ar"
        code = (locale.getlocale()[0] or "").lower()
        if code.startswith("ar") or "arabic" in code:
            return "ar"
    except Exception:
        pass
    return "en"


CATEGORIES: dict[str, set[str]] = {
    "video": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
              "3gp", "ts", "m2ts", "mts", "vob", "ogv"},
    "image": {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic", "heif",
              "raw", "cr2", "cr3", "nef", "arw", "dng", "psd", "svg", "ico", "avif"},
    "archive": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "zst", "lz", "cab",
                "iso", "img", "vhd", "vhdx", "vmdk", "wim"},
    "program": {"exe", "msi", "msix", "appx", "dll", "bat", "cmd", "com", "sys",
                "apk", "jar", "deb", "rpm", "appimage", "bin", "run"},
    "audio": {"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "aiff", "alac"},
    "document": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "epub",
                 "odt", "ods", "odp", "rtf", "md", "log"},
}
FILTER_KEYS = ["all"] + list(CATEGORIES)
EXT_TO_CAT = {ext: key for key, exts in CATEGORIES.items() for ext in exts}

INSTALLER_EXTS = {"exe", "msi", "msix", "appx", "iso"}
DUMP_EXTS = {"dmp", "mdmp", "hdmp"}
LOG_EXTS = {"log", "etl"}

CACHE_DIR_NAMES = {"cache", "caches", "code cache", "gpucache", "cache2", "shadercache", "dawncache",
                   "grshadercache", "graphitedawncache", "inetcache", "crashdumps", "d3dscache",
                   "dxcache", "glcache",  # graphics drivers (NVIDIA, AMD) keep compiled shaders here
                   "temp", "tmp"}
DEV_DIR_NAMES = {"node_modules", "__pycache__", ".gradle", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                 ".next", ".nuxt", ".tox", ".parcel-cache", ".turbo", ".angular", ".dart_tool"}
JUNK_DIRS = {**{n: "cache" for n in CACHE_DIR_NAMES}, **{n: "dev" for n in DEV_DIR_NAMES}}


# crash dumps and big logs count as clean-up only where programs keep them (app data, temp, crash folders):
# elsewhere a .dmp or .log can be real data, such as a database export or a lab result
CRASH_DIR_NAMES = {"crashdumps", "crash reports", "crashreports", "crashes", "minidump", "crashpad"}


def _diagnostic_place(path: str) -> bool:
    norm = os.path.normcase(os.path.normpath(path))
    if any(norm.startswith(root + os.sep) for root in APP_DATA_PATHS + TEMP_PATHS):
        return True
    return any(part in CRASH_DIR_NAMES for part in norm.lower().split(os.sep)[:-1])


# duplicates are looked for in the user's own files only: copies inside programs, code repositories and
# package folders belong together, and deleting one of them breaks the program or the repository
NO_DUP_DIR_NAMES = {".git", ".svn", ".hg", "site-packages", "dist-packages", "steamapps", ".venv", "venv",
                    "program files", "program files (x86)", "windowsapps", ".cargo", ".rustup", ".m2", ".nuget",
                    "anaconda3", "miniconda3", ".conda", ".vscode", ".cursor", ".nvm", ".npm",
                    # deleted files waiting in a recycle bin or trash: never "the original" of a live file
                    "$recycle.bin", "system volume information", "trash"}


def _no_dup_name(name: str) -> bool:
    name = name.lower()
    return name in NO_DUP_DIR_NAMES or name.startswith(".trash")  # .Trash-1000 on Linux drives


def _dup_excluded(path: str) -> bool:
    """A file or folder that is part of a program, a repository or disposable data (no duplicates there)."""
    norm = os.path.normcase(os.path.normpath(path))
    if any(norm == root or norm.startswith(root + os.sep)
           for root in BLOCKED_PATHS + SENSITIVE_PATHS + TEMP_PATHS):
        return True
    parts = norm.lower().split(os.sep)
    return any(_no_dup_name(part) or part in JUNK_DIRS for part in parts)


def file_extension(path: str) -> str:
    return os.path.splitext(path)[1][1:].lower()


# generic temp/tmp names count as cache only for the system temp folder
GENERIC_TEMP_NAMES = {"temp", "tmp"}


# "cache" / "caches" are common words: they count only inside app-data folders, never in code libraries
GENERIC_CACHE_NAMES = {"cache", "caches"}


# node_modules is a leftover only next to a project (package.json), never inside an installed tool:
# VS Code extensions, Node version managers or npm's own global folder would break without it
_TOOL_DIR_NAMES = {".vscode", ".vscode-insiders", ".vscode-server", ".cursor", ".windsurf", ".nvm", ".npm-global",
                   ".volta", ".fnm", "nodejs"}


def _project_node_modules(path: str) -> bool:
    norm = os.path.normcase(os.path.normpath(path))
    if any(norm.startswith(root + os.sep) for root in APP_DATA_PATHS):
        return False
    if any(part in _TOOL_DIR_NAMES for part in norm.lower().split(os.sep)):
        return False
    return os.path.isfile(os.path.join(os.path.dirname(path), "package.json"))


def junk_kind(path: str, name: str) -> str | None:
    lower = name.lower()
    if lower in GENERIC_TEMP_NAMES:
        return "cache" if os.path.normcase(os.path.normpath(path)) in TEMP_PATHS else None
    if lower in GENERIC_CACHE_NAMES:
        norm = os.path.normcase(os.path.normpath(path))
        if "site-packages" in norm or not any(norm.startswith(root + os.sep) for root in APP_DATA_PATHS):
            return None
    if lower == ".gradle" and os.path.normcase(os.path.dirname(os.path.normpath(path))) in HOME_PATHS:
        return None  # ~/.gradle holds settings and credentials, not just a project's build files
    if lower == "node_modules" and not _project_node_modules(path):
        return None
    return JUNK_DIRS.get(lower)


def is_cache_dir(path: str) -> bool:
    return junk_kind(path, os.path.basename(path)) == "cache"


def _csv_safe(text: str) -> str:
    """Neutralise spreadsheet formulas in exported cells."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.2f} {unit}"
        num /= 1024
    return f"{num:.2f} PB"


_MONTHS = (("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
            "ديسمبر"),
           ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"))


def fmt_day(ts: float | None) -> str:
    """"3 Dec" / "3 ديسمبر", with the year when it is not this year."""
    try:
        day = time.localtime(ts)
    except (OSError, OverflowError, ValueError, TypeError):
        return "—"
    if not ts:
        return "—"
    text = f"{day.tm_mday} {_MONTHS[0 if LANG == 'ar' else 1][day.tm_mon - 1]}"
    return text if day.tm_year == time.localtime().tm_year else f"{text} {day.tm_year}"


def fmt_date(ts: float | None) -> str:
    if not ts:
        return "—"
    try:
        return time.strftime("%Y-%m-%d", time.localtime(ts))
    except (OSError, OverflowError, ValueError):
        return "—"


_CONTROL_CHARS = re.compile("[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def shorten_middle(text: str, max_len: int = 95) -> str:
    text = _CONTROL_CHARS.sub("?", text)
    if len(text) <= max_len:
        return text
    half = (max_len - 3) // 2
    return text[:half] + "..." + text[-half:]


def is_drive_root(path: str) -> bool:
    path = os.path.abspath(path)
    return os.path.dirname(path) == path or os.path.ismount(path)


def _natural_key(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", str(text).replace(",", ""))]



_ARABIC_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
_LTR_RE = re.compile(r"[0-9A-Za-z]")
_RLE, _PDF, _LRM = "\u202b", "\u202c", "\u200e"


def _rtl_line(line: str) -> str:
    parts = re.split(r"(\s+)", line)
    out: list[str] = []
    in_ltr = False
    for i, part in enumerate(parts):
        if i % 2:
            out.append(part)
            continue
        is_ltr = bool(_LTR_RE.search(part)) and not _ARABIC_RE.search(part)
        if is_ltr and not in_ltr:
            out.append(_LRM)
        elif not is_ltr and in_ltr:
            out.insert(len(out) - 1, _LRM)
        out.append(part)
        in_ltr = is_ltr
    if in_ltr:
        out.append(_LRM)
    return _RLE + "".join(out) + _PDF


def rtl(text: str) -> str:
    """Prepare mixed Arabic text for native dialogs (no-op in English or on Linux)."""
    if not is_rtl() or not IS_WIN or not _ARABIC_RE.search(text):
        return text
    return "\n".join(_rtl_line(line) for line in text.split("\n"))


# Linux: Tk draws Arabic letters unjoined and lays every line out left to right. The text is turned into
# its final visual form before Tk sees it: letters joined (arabic-reshaper), then put in display order
# (python-bidi). Windows does this itself, so nothing changes there.
_BIDI = None
if not IS_WIN:
    try:
        import arabic_reshaper
        # bidi.algorithm (all python-bidi versions) also mirrors brackets: "(", "«" face the right way.
        # The newer bidi.get_display does not.
        from bidi.algorithm import get_display
        _BIDI = (arabic_reshaper.reshape, get_display)
    except ImportError:
        pass
_LRE, _PDF_MARK = "\u202a", "\u202c"
# Tk on Linux cannot draw colour emoji (some emoji fonts even crash it): a plain mark there instead
ROW_ICON_SIZES = (16, 20, 24, 32)  # assets/<folder|file>_<size>.png, and <folder|file>_sel_<size>.png for a selected row
BLOCK_MARK = "⛔" if IS_WIN else "⊘"
# numbers, Latin words and paths stay one left-to-right block: "13.32 GB" never turns into "GB 13.32"
_LTR_RUN_RE = re.compile(r"[A-Za-z0-9/~][A-Za-z0-9.,:%/\\_+#×~-]*(?:\s+[A-Za-z0-9/~][A-Za-z0-9.,:%/\\_+#×~-]*)*")


def visual(text):
    """Linux only: logical text -> what Tk must draw. Unchanged elsewhere, or without Arabic."""
    if _BIDI is None or not isinstance(text, str) or not _ARABIC_RE.search(text):
        return text
    reshape, display = _BIDI
    base = "R" if is_rtl() else "L"
    lines = []
    for line in text.split("\n"):
        if _ARABIC_RE.search(line):
            marked = _LTR_RUN_RE.sub(lambda m: _LRE + m.group(0) + _PDF_MARK, line)
            line = display(reshape(marked), base_dir=base).replace(_LRE, "").replace(_PDF_MARK, "")
        lines.append(line)
    return "\n".join(lines)


def wrap_for_display(text: str, width: int) -> str:
    """Line breaks made before the reordering: Tk's own wrapping of reordered text would put lines in reverse."""
    if _BIDI is None or not _ARABIC_RE.search(text):
        return text
    import textwrap
    return "\n".join("\n".join(textwrap.wrap(paragraph, width) or [""]) for paragraph in text.split("\n"))


def _install_bidi_layer() -> None:
    """Linux: CTk labels, buttons, switches, check boxes and menus get visual() text automatically.
    RtlText passes bidi_done=True: its pieces are already in visual form."""
    if _BIDI is None:
        return

    def patch(cls) -> None:
        init, configure = cls.__init__, cls.configure

        def new_init(self, *args, bidi_done: bool = False, **kwargs):
            if "text" in kwargs and not bidi_done:
                kwargs["text"] = visual(kwargs["text"])
            init(self, *args, **kwargs)

        def new_configure(self, *args, bidi_done: bool = False, **kwargs):
            if "text" in kwargs and not bidi_done:
                kwargs["text"] = visual(kwargs["text"])
            return configure(self, *args, **kwargs)

        cls.__init__, cls.configure = new_init, new_configure

    for cls in (ctk.CTkLabel, ctk.CTkButton, ctk.CTkSwitch, ctk.CTkCheckBox):
        patch(cls)
    add_command = tk.Menu.add_command

    def menu_add_command(self, cnf=None, **kwargs):
        if "label" in kwargs:
            kwargs["label"] = visual(kwargs["label"])
        return add_command(self, cnf or {}, **kwargs)

    tk.Menu.add_command = menu_add_command


_install_bidi_layer()
_VISUAL_DONE = {"bidi_done": True} if _BIDI is not None else {}


def split_bidi_segments(text: str) -> list[tuple[str, int]]:
    """Split a line into single-direction segments: (text, spaces after it)."""
    parts = re.split(r"(\s+)", text.strip())
    segments: list[list] = []
    last_kind = None
    for i in range(0, len(parts), 2):
        word = parts[i]
        spaces = len(parts[i + 1]) if i + 1 < len(parts) else 0
        if not word:
            continue
        kind = "ar" if _ARABIC_RE.search(word) else ("lt" if _LTR_RE.search(word) else "n")
        # long Arabic runs are cut at word gaps (never after punctuation): Tk would split them in the wrong order
        if segments and kind == last_kind and kind != "n" and (kind != "ar" or len(segments[-1][0]) + len(word) < 50
                                                               or segments[-1][0][-1] in ".،,:;!؟?»)…"):
            segments[-1][0] += " " * segments[-1][1] + word
            segments[-1][1] = spaces
        else:
            segments.append([word, spaces])
        last_kind = kind
    return [(seg, gap) for seg, gap in segments]


class _Dialogs:

    def __getattr__(self, name: str):
        func = getattr(messagebox, name)

        def wrapper(title: str, message: str = "", **kwargs):
            if _BIDI is not None:
                return func(title, visual(wrap_for_display(message, 70)), **kwargs)
            return func(title, rtl(message), **kwargs)
        return wrapper


dialogs = _Dialogs()


SAFE, WARN, BLOCK = "safe", "warn", "block"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _build_protected_lists() -> tuple[list[str], list[str]]:
    """BLOCKED: never deletable.  SENSITIVE: deletable after a strong warning."""
    blocked: list[str] = []
    sensitive: list[str] = []
    if IS_WIN:
        sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
        windir = os.environ.get("SystemRoot") or os.environ.get("windir") or sys_drive + "Windows"
        blocked += [windir] + [sys_drive + name for name in (
            "System Volume Information", "$Recycle.Bin", "$WinREAgent", "Recovery", "Boot", "bootmgr",
            "BOOTNXT", "pagefile.sys", "hiberfil.sys", "swapfile.sys", "DumpStack.log.tmp", "Config.Msi")]
        for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "APPDATA", "LOCALAPPDATA"):
            if os.environ.get(var):
                sensitive.append(os.environ[var])
    else:
        blocked += ["/bin", "/sbin", "/usr", "/etc", "/var", "/dev", "/boot", "/lib", "/lib32", "/lib64", "/proc",
                    "/sys", "/root", "/snap", "/tmp", "/swapfile", "/swap.img"]  # /tmp itself; the user's temp files inside stay deletable
        sensitive += ["/opt", "/srv"]
    return _with_aliases(blocked), _with_aliases(sensitive)


_ADMIN_SHARE = re.compile(r"^\\\\[^\\]+\\([a-z])\$(\\.*)?$")  # \\host\c$\... (already lower-cased)


def _path_forms(path: str) -> list[str]:
    """All spellings of a path (real path, device path, admin share) so aliases can't bypass the rules."""
    forms = [_norm(path)]
    try:
        forms.append(_norm(os.path.realpath(path)))
    except (OSError, ValueError):
        pass
    if IS_WIN:
        for p in list(forms):
            if p.startswith(("\\\\?\\", "\\\\.\\")):
                rest = p[4:]
                forms.append("\\\\" + rest[4:] if rest.startswith("unc\\") else rest)
        for p in list(forms):
            match = _ADMIN_SHARE.match(p)
            if match:
                forms.append(match.group(1) + ":" + (match.group(2) or "\\"))
    return list(dict.fromkeys(forms))


def _with_aliases(paths: list[str]) -> list[str]:
    return list(dict.fromkeys(form for p in paths for form in _path_forms(p)))


BLOCKED_PATHS, SENSITIVE_PATHS = _build_protected_lists()
HOME_PATHS = _with_aliases([os.path.expanduser("~")])
TEMP_PATHS = _with_aliases([tempfile.gettempdir()])
_USERS_DIR = os.path.dirname(os.path.abspath(os.path.expanduser("~")))
USERS_PATHS = [] if os.path.dirname(_USERS_DIR) == _USERS_DIR else _with_aliases([_USERS_DIR])
if not IS_WIN and "/home" not in USERS_PATHS:
    USERS_PATHS += _with_aliases(["/home"])  # e.g. as root (home /root): the users' folders stay protected


def _app_data_roots() -> list[str]:
    if IS_WIN:
        roots = [os.environ.get(var) for var in ("APPDATA", "LOCALAPPDATA")]  # not ProgramData: shared by the system
    else:
        roots = [os.path.expanduser(p) for p in ("~/.cache", "~/.config", "~/.local/share")]
    return _with_aliases([r for r in roots if r])


APP_DATA_PATHS = _app_data_roots()
def _known_folder(guid: str) -> str | None:
    """Windows: where a known folder (Downloads, Documents, ...) really is: users can move it, e.g. to OneDrive."""
    try:
        import ctypes
        import uuid
        from ctypes import wintypes
        folder_id = ctypes.create_string_buffer(uuid.UUID(guid).bytes_le, 16)
        get_path = ctypes.windll.shell32.SHGetKnownFolderPath
        get_path.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        get_path.restype = ctypes.c_long
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        buffer = ctypes.c_void_p()
        if get_path(folder_id, 0, None, ctypes.byref(buffer)) == 0 and buffer.value:
            path = ctypes.wstring_at(buffer.value)
            free(buffer)
            return path or None
    except (OSError, AttributeError, ValueError):
        pass
    return None


def downloads_dir() -> str:
    """The real Downloads folder: users can move it to another place or drive."""
    default = os.path.join(os.path.expanduser("~"), "Downloads")
    try:
        if IS_WIN:
            return _known_folder("374DE290-123F-4565-9164-39C4925E467B") or default
        else:
            with open(os.path.expanduser("~/.config/user-dirs.dirs"), encoding="utf-8") as fh:
                match = re.search(r'^XDG_DOWNLOAD_DIR="(.+)"', fh.read(), re.M)
            if match:
                return os.path.expandvars(match.group(1))
    except (OSError, AttributeError, ValueError):
        pass
    return default


# Windows Security's controlled folder access (ransomware protection) blocks unknown apps from changing files in
# these folders, and shows a notice each time. Folders a user added to it can't be read without admin rights.
_CFA_FOLDERS = ("FDD39AD0-238F-46AF-ADB4-6C85480369C7", "33E28130-4E1E-4676-835A-98395C3BC3BB",  # Documents, Pictures
                "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "4BD8D571-6D19-48D3-BE97-422220080E43",  # Videos, Music
                "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "1777F761-68AD-4D8A-87BD-30B759FA33DD",  # Desktop, Favorites
                "ED4824AF-DCE4-45A8-81E2-FC7965083634", "B6EBFB86-6907-413C-9AF7-4FC2ABF07CC5",  # the Public ones
                "2400183A-6185-49FB-A2D8-4A392A602BA3", "3214FAB5-9757-4298-BB61-92A9DEAA44FF",
                "C4AA340D-F20F-4863-AFEF-F87EF2E6BA25")
CFA_PATHS = _with_aliases([p for p in map(_known_folder, _CFA_FOLDERS) if p]) if IS_WIN else []


def _cfa_enabled() -> bool:
    """Is controlled folder access on? 2 and 4 only log, 3 guards the disk itself but not these folders."""
    if not IS_WIN:
        return False
    import winreg
    base = "SOFTWARE\\{}Microsoft\\Windows Defender\\Windows Defender Exploit Guard\\Controlled Folder Access"
    for key in (base.format("Policies\\"), base.format("")):  # a policy set by an organisation wins
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                return winreg.QueryValueEx(handle, "EnableControlledFolderAccess")[0] == 1
        except OSError:
            continue
    return False


def cfa_blocks(path: str, enabled: bool | None = None) -> bool:
    """Would controlled folder access stop this app from deleting `path`?"""
    if not CFA_PATHS or not (_cfa_enabled() if enabled is None else enabled):
        return False
    p = _norm(path)
    return any(p == folder or p.startswith(folder + os.sep) for folder in CFA_PATHS)


_NO_DUP_ROOTS = set(BLOCKED_PATHS + SENSITIVE_PATHS + TEMP_PATHS)
DOWNLOADS_PREFIX = os.path.join(_norm(downloads_dir()), "")
if not os.path.splitdrive(DOWNLOADS_PREFIX)[1].strip(os.sep):
    DOWNLOADS_PREFIX = "\0"  # Downloads is a whole drive: no file there is "an old installer" by place alone
_SEVERITY = {SAFE: 0, WARN: 1, BLOCK: 2}


_MOUNTED_WINDOWS = re.compile(
    r"^/(?:mnt|media|run/media)/(?:[^/]+/){0,2}(windows|\$recycle\.bin|system volume information|pagefile\.sys|"
    r"hiberfil\.sys|swapfile\.sys|program files|program files \(x86\)|programdata)(?:/|$)", re.I)


def _check_one(p: str) -> tuple[str, str]:
    sep = os.sep
    if os.path.dirname(p) == p:
        return BLOCK, "reason_root"
    if p in HOME_PATHS:
        return BLOCK, "reason_home"
    for temp in TEMP_PATHS:  # the user's temp folder is deletable (on Linux it may live under the blocked /var)
        if p.startswith(temp + sep):
            return SAFE, ""
    in_home = any(p.startswith(h + sep) for h in HOME_PATHS)
    for blocked in BLOCKED_PATHS:
        if (p == blocked or p.startswith(blocked + sep)) and not in_home:
            return BLOCK, "reason_system"
    if IS_WIN and os.path.splitdrive(p)[1].lstrip(sep).split(sep, 1)[0] in ("$recycle.bin",
                                                                          "system volume information"):
        return BLOCK, "reason_system"  # on every drive, not only the system one
    if not IS_WIN:
        mounted = _MOUNTED_WINDOWS.match(p)  # a Windows drive mounted in Linux: its system stays protected
        if mounted:
            if mounted.group(1).lower() in ("program files", "program files (x86)", "programdata"):
                return WARN, "reason_sensitive"
            return BLOCK, "reason_system"
    if p in USERS_PATHS:
        return BLOCK, "reason_contains"  # C:\Users or /home itself: every user's folder is inside
    for users in USERS_PATHS:
        if p.startswith(users + sep) and not any(p == h or p.startswith(h + sep) for h in HOME_PATHS):
            name = p[len(users) + 1:].split(sep, 1)[0]
            if p == users + sep + name or name in ("default", "default user", "all users"):
                return BLOCK, "reason_profile"
            return WARN, "reason_profile"
    if p in SENSITIVE_PATHS:
        return BLOCK, "reason_core"
    for protected in BLOCKED_PATHS + SENSITIVE_PATHS + HOME_PATHS:
        if protected.startswith(p + sep):
            return BLOCK, "reason_contains"
    for sens in SENSITIVE_PATHS:
        if p.startswith(sens + sep):
            return WARN, "reason_sensitive"
    if IS_WIN and file_extension(p) in {"sys", "dll", "drv"}:
        return WARN, "reason_driver"
    return SAFE, ""


@functools.lru_cache(maxsize=8192)
def check_path_safety(path: str) -> tuple[str, str]:
    """Return (SAFE | WARN | BLOCK, reason translation key) — the strictest over every alias."""
    return max((_check_one(p) for p in _path_forms(path)), key=lambda result: _SEVERITY[result[0]])


def _known_form(path: str) -> str:
    return os.path.normpath(path).replace("\\", "/").lower()


@functools.lru_cache(maxsize=1)
def wsl_disks() -> dict[str, str]:
    """Each WSL disk this user has (in _known_form) and the name of its Linux distro, from the registry."""
    disks: dict[str, str] = {}
    if not IS_WIN:
        return disks
    import winreg
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Lxss")
    except OSError:
        return disks
    with root:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            try:
                with winreg.OpenKey(root, sub) as key:
                    name = str(winreg.QueryValueEx(key, "DistributionName")[0])
                    base = str(winreg.QueryValueEx(key, "BasePath")[0])
                    try:
                        vhd = str(winreg.QueryValueEx(key, "VhdFileName")[0])
                    except OSError:
                        vhd = "ext4.vhdx"
            except OSError:
                continue
            if base.startswith("\\\\?\\"):
                base = base[4:]
            disks[_known_form(os.path.join(base, vhd))] = name
    return disks


def vhd_steps(path: str, key: str) -> str:
    """What to do, step by step, to give a WSL or Docker disk's free space back to Windows: for the user to
    follow. The app runs none of it (it would stop their Linux, and compacting needs an administrator)."""
    if key == "docker":
        return t("steps_docker", path=path)
    name = wsl_disks().get(_known_form(path)) or "<name>"
    try:
        sparse = getattr(os.stat(path), "st_file_attributes", 0) & 0x200  # FILE_ATTRIBUTE_SPARSE_FILE
    except OSError:
        sparse = 0
    return t("steps_wsl_sparse" if sparse else "steps_wsl", name=name, path=path)


# Folders Windows keeps from a normal user, where the space a drive scan could not see usually is
LOCKED_PLACES = [
    ("restore", re.compile(r"[a-z]:/system volume information")),
    ("search", re.compile(r"[a-z]:/programdata/microsoft/search(/.*)?")),
    ("apps", re.compile(r"[a-z]:/program files/windowsapps")),
    ("services", re.compile(r"[a-z]:/windows/serviceprofiles/.+")),
    ("wer", re.compile(r"[a-z]:/programdata/microsoft/windows/wer/.+")),
    ("bin", re.compile(r"[a-z]:/\$recycle\.bin/.+")),  # this user's own bin opens: these are Windows' or others'
    ("users", re.compile(r"[a-z]:/users/[^/]+")),
    ("recovery", re.compile(r"[a-z]:/recovery")),
]
LOCKED_SHRINK = {"restore", "search", "apps", "services", "wer"}  # the user can make these smaller
DENIED_MAX = 5000  # folders the scan keeps a note of not being allowed to open


def locked_places(paths) -> tuple[list[str], int]:
    """The known places among the folders a scan could not open, and how many other folders there were."""
    found, others = set(), 0
    for path in paths:
        p = _known_form(path)
        key = next((k for k, rule in LOCKED_PLACES if rule.fullmatch(p)), None)
        if key:
            found.add(key)
        else:
            others += 1
    return [k for k, _ in LOCKED_PLACES if k in found], others


_VM_DISK_EXTS = {"vmdk", "vdi", "vhd", "vhdx", "qcow2"}
_CLOUD_DIR = re.compile(r"/(onedrive( - [^/]+)?|dropbox|google drive|icloud ?drive)(/|$)")
KNOWN_ITEMS = [
    ("windows_old", lambda p, n, d: d and n == "windows.old"),
    ("win_upgrade", lambda p, n, d: d and n in ("$windows.~bt", "$windows.~ws")),
    ("hiberfil", lambda p, n, d: not d and re.fullmatch(r"[a-z]:/hiberfil\.sys", p) is not None),
    ("pagefile", lambda p, n, d: not d and re.fullmatch(r"[a-z]:/(pagefile|swapfile)\.sys", p) is not None),
    ("winsxs", lambda p, n, d: d and re.fullmatch(r"[a-z]:/windows/winsxs", p) is not None),
    ("win_installer", lambda p, n, d: d and re.fullmatch(r"[a-z]:/windows/installer", p) is not None),
    # Docker Desktop keeps its disks in a WSL distro of its own (docker-desktop), so it comes before WSL
    ("docker", lambda p, n, d: n == "docker_data.vhdx" or "/dockerdesktopwsl" in p
     or "/appdata/local/docker/wsl/" in p + "/" or wsl_disks().get(p, "").startswith("docker-desktop")),
    ("wsl", lambda p, n, d: n == "ext4.vhdx" or p in wsl_disks()),
    ("vm", lambda p, n, d: not d and file_extension(n) in _VM_DISK_EXTS),
    ("steam", lambda p, n, d: "/steamapps/" in p + "/"),
    ("epic", lambda p, n, d: "/epic games/" in p + "/"),
    ("xbox", lambda p, n, d: "/xboxgames/" in p + "/"),
    ("whatsapp", lambda p, n, d: "whatsappdesktop_" in p or "net.whatsapp" in p or "/whatsapp/" in p + "/"),
    ("telegram", lambda p, n, d: "/telegram desktop/" in p + "/"),
    ("iphone", lambda p, n, d: "/mobilesync/backup/" in p + "/"),
    ("android", lambda p, n, d: "/.android/avd/" in p + "/" or "/android/sdk/" in p + "/"),
    ("adobe", lambda p, n, d: re.search(r"/media cache( files)?(/|$)", p) is not None),
    ("zoom", lambda p, n, d: "/documents/zoom/" in p + "/"),
    ("captures", lambda p, n, d: "/videos/captures/" in p + "/"),
    ("drivers", lambda p, n, d: d and re.fullmatch(r"[a-z]:/(amd|nvidia|intel)", p) is not None),
    ("cloud", lambda p, n, d: _CLOUD_DIR.search(p) is not None),
    ("downloads", lambda p, n, d: d and p + "/" == DOWNLOADS_PREFIX.replace("\\", "/").lower()),
    ("ost", lambda p, n, d: not d and n.endswith(".ost")),
    ("pst", lambda p, n, d: not d and n.endswith(".pst")),
    ("iso", lambda p, n, d: not d and n.endswith(".iso")),
]


def identify(path: str, is_dir: bool) -> str | None:
    p = _known_form(path)
    name = p.rsplit("/", 1)[-1]
    return next((key for key, test in KNOWN_ITEMS if test(p, name, is_dir)), None)


def resource_path(name: str) -> str:
    """A file shipped with the app, also when it runs as a packaged .exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def app_data_dir() -> str:
    if IS_WIN:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_NAME)


def _read_json(name: str) -> dict:
    try:
        with open(os.path.join(app_data_dir(), name), "r", encoding="utf-8", errors="surrogateescape") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_write_lock = threading.Lock()


_NAME_BREAKERS = ("/", "\\", ":") if IS_WIN else ("/",)


def _valid_tree(node, depth: int = 0) -> bool:
    """A treemap node from a saved scan: [size, name, children | None], each name one plain file name."""
    if not (isinstance(node, list) and len(node) == 3 and isinstance(node[0], int) and node[0] >= 0
            and isinstance(node[1], str) and depth < 200):
        return False
    if depth and (not node[1] or node[1] in (".", "..") or any(c in node[1] for c in _NAME_BREAKERS)):
        return False
    children = node[2]
    return children is None or (isinstance(children, list) and len(children) <= MAX_CHILDREN
                                and all(_valid_tree(child, depth + 1) for child in children))


def _write_json(name: str, data: dict | str) -> None:
    """Atomic write of a dict or ready JSON text; failures are ignored."""
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    with _write_lock:
        try:
            folder = app_data_dir()
            os.makedirs(folder, exist_ok=True)
            target = os.path.join(folder, name)
            with open(target + ".tmp", "w", encoding="utf-8", errors="surrogateescape") as fh:
                fh.write(text)
            os.replace(target + ".tmp", target)
        except (OSError, ValueError):
            pass


def load_settings() -> dict:
    return _read_json("settings.json")


def save_settings(settings: dict) -> None:
    _write_json("settings.json", settings)


def load_history(root: str) -> dict | None:
    entry = _read_json("history.json").get(_norm(root))
    if isinstance(entry, dict) and isinstance(entry.get("folders"), dict):
        return entry
    return None


def save_history(root: str, folders: dict[str, int]) -> None:
    data = {k: v for k, v in _read_json("history.json").items()
            if isinstance(v, dict) and isinstance(v.get("time", 0), (int, float))}
    data[_norm(root)] = {"time": time.time(), "folders": folders}
    if len(data) > 15:
        newest = sorted(data.items(), key=lambda kv: kv[1].get("time", 0), reverse=True)[:15]
        data = dict(newest)
    _write_json("history.json", data)


def _bounded_push(heap: list, item: tuple, limit: int = KEEP_N) -> None:
    """Keep only the `limit` largest items (min-heap) — constant memory on any disk."""
    if len(heap) < limit:
        heapq.heappush(heap, item)
    elif item[0] > heap[0][0]:
        heapq.heapreplace(heap, item)


def _is_junction(entry: os.DirEntry) -> bool:
    if not IS_WIN:
        return False
    try:
        if hasattr(entry, "is_junction") and entry.is_junction():
            return True
        return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == _REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GetCompressedFileSizeW = _kernel32.GetCompressedFileSizeW
    _GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    _GetCompressedFileSizeW.restype = wintypes.DWORD
    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                             wintypes.DWORD, wintypes.HANDLE]
    _CreateFileW.restype = wintypes.HANDLE
    _GetFileInformationByHandleEx = _kernel32.GetFileInformationByHandleEx
    _GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _GetFileInformationByHandleEx.restype = wintypes.BOOL
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _GetVolumePathNameW = _kernel32.GetVolumePathNameW
    _GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    _GetVolumeInformationW = _kernel32.GetVolumeInformationW
    _GetVolumeInformationW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]
    _GetDriveTypeW = _kernel32.GetDriveTypeW
    _GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    _INVALID_HANDLE = wintypes.HANDLE(-1).value


def _local_ntfs(path: str) -> bool:
    """True on a local NTFS drive: the file system whose file IDs are trusted to tell hard links apart
    (network drives and ReFS may give IDs that are not unique)."""
    if not IS_WIN or path.startswith("\\\\"):
        return False
    volume, fs_name = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(64)
    if not _GetVolumePathNameW(path, volume, len(volume)) or _GetDriveTypeW(volume.value) == 4:  # 4 = network
        return False
    if not _GetVolumeInformationW(volume.value, None, 0, None, None, None, fs_name, len(fs_name)):
        return False
    return fs_name.value == "NTFS"


class _WinStat:
    """The part of os.stat the scan uses, read from the folder listing. st_ino is the file ID."""
    __slots__ = ("st_size", "st_mtime", "st_birthtime", "st_file_attributes", "st_ino")
    st_mode, st_nlink, st_dev = stat.S_IFREG, 0, 0


class _WinEntry:
    """Stands in for os.DirEntry in the scan."""
    __slots__ = ("name", "path", "folder", "tag", "st")

    def is_symlink(self) -> bool:
        return self.tag == _REPARSE_TAG_SYMLINK

    def is_junction(self) -> bool:
        return self.tag == _REPARSE_TAG_MOUNT_POINT

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return self.folder

    def stat(self, follow_symlinks: bool = True):
        return self.st


class _WinDir:
    """os.scandir for Windows that also gives each file's ID, so a file with hard links is recognised in every
    folder it appears in without an extra call per file (os.scandir leaves the ID out). Raises OSError like it."""
    # FILE_ID_BOTH_DIR_INFO: next entry, creation time, last write time, size, attributes, name length, reparse
    # tag; ID at 96, name at 104
    _HEAD = struct.Struct("<I4xq8xq8xq8xIII")
    _ID = struct.Struct("<q")
    _local = threading.local()

    def __init__(self, path: str):
        self._prefix = path if path.endswith("\\") else path + "\\"
        long_path = path if path.startswith("\\\\?\\") else "\\\\?\\" + path
        # 1 = list the folder, 7 = let others read, write and delete, 3 = it must exist, 0x02000000 = a folder
        handle = _CreateFileW(long_path, 1, 7, None, 3, 0x02000000, None)
        if not handle or handle == _INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = handle
        self._entries: list = []
        self._pos = 0
        self._info_class = 11  # FileIdBothDirectoryRestartInfo, then FileIdBothDirectoryInfo (10)

    def __iter__(self):
        return self

    def __next__(self) -> _WinEntry:
        while self._pos >= len(self._entries):
            if self._handle is None or not self._read():
                self.close()
                raise StopIteration
        entry = self._entries[self._pos]
        self._pos += 1
        return entry

    def _read(self) -> bool:
        buf = getattr(self._local, "buf", None)
        if buf is None:
            buf = self._local.buf = ctypes.create_string_buffer(64 * 1024)
        if not _GetFileInformationByHandleEx(self._handle, self._info_class, buf, len(buf)):
            error = ctypes.get_last_error()
            if error == 18:  # no more files
                return False
            raise ctypes.WinError(error)
        self._info_class = 10
        raw, offset, entries, prefix = buf.raw, 0, [], self._prefix
        while True:
            step, born, mtime, size, attributes, name_len, tag = self._HEAD.unpack_from(raw, offset)
            name = raw[offset + 104:offset + 104 + name_len].decode("utf-16-le", "surrogatepass")
            if name != "." and name != "..":
                entry = _WinEntry()
                entry.name, entry.path = name, prefix + name
                entry.folder = bool(attributes & 0x10)
                entry.tag = tag if attributes & 0x400 else 0  # for a reparse point this field holds its tag
                entry.st = None
                if not entry.folder:
                    st = entry.st = _WinStat()
                    st.st_size, st.st_file_attributes = size, attributes
                    st.st_mtime = (mtime - 116444736000000000) / 1e7
                    st.st_birthtime = (born - 116444736000000000) / 1e7
                    st.st_ino = self._ID.unpack_from(raw, offset + 96)[0]
                entries.append(entry)
            if not step:
                break
            offset += step
        self._entries, self._pos = entries, 0
        return True

    _handle = None  # stays None when the folder could not be opened

    def close(self) -> None:
        if self._handle is not None:
            _CloseHandle(self._handle)
            self._handle = None

    def __del__(self):
        self.close()


def _on_disk_size(path: str, st: os.stat_result) -> int:
    """Real space used on disk (a sparse 512 GB virtual disk may only use 3 GB)."""
    if IS_WIN:
        attributes = getattr(st, "st_file_attributes", 0)
        if attributes & _ATTR_CLOUD_PLACEHOLDER:
            return 0
        if not attributes & _ATTR_SPARSE_OR_COMPRESSED:
            return st.st_size
        high = wintypes.DWORD(0)
        low = _GetCompressedFileSizeW(path, ctypes.byref(high))
        if low == 0xFFFFFFFF and ctypes.get_last_error() != 0:
            return st.st_size
        return (high.value << 32) + low
    blocks = getattr(st, "st_blocks", None)
    if blocks is not None and blocks * 512 < st.st_size:
        return blocks * 512
    return st.st_size


class _Frame:
    __slots__ = ("path", "name", "it", "size", "files", "newest", "children", "junk", "in_junk", "no_dup",
                 "keep_cut", "kept", "kept_files")

    def __init__(self, path: str, name: str, it, junk: str | None, in_junk: bool, no_dup: bool = False,
                 keep_cut: float = 0.0):
        self.path, self.name, self.it = path, name, it
        self.size = self.files = 0
        self.keep_cut = keep_cut  # inside a cache: what arrived or changed after this stays when it is emptied
        self.kept = self.kept_files = 0
        self.newest = 0.0
        self.children: list = []
        self.junk = junk
        self.in_junk = in_junk
        self.no_dup = no_dup


class ScanWorker(threading.Thread):
    """Iterative DFS scanner (no recursion limit); talks to the UI only through a queue."""

    def __init__(self, root: str, out_q: queue.Queue, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.root = os.path.abspath(root)
        self.q = out_q
        self.stop_event = stop_event

        self.heaps: dict[str, list] = {key: [] for key in FILTER_KEYS}
        self.folder_heap: list = []
        self.junk: dict[str, list] = {"cache": [], "dev": []}
        self.installers: list = []
        self.old_files: list = []
        self.dumps: list = []
        self.stale: list = []
        self.dup_sizes: dict[int, list[str]] = {}
        self.seen_links: set[tuple[int, int]] = set()
        self.file_ids = _local_ntfs(self.root)
        self.seen_records = bytearray()  # Windows, see RECORD_MASK
        self.big_folders: dict[str, int] = {}
        self.tree: list | None = None

        self.files = self.dirs = self.total_bytes = self.errors = 0
        self.denied: list[str] = []
        self.node_min = NODE_MIN
        now = time.time()
        self.old_cut = now - OLD_FILE_AGE
        self.stale_cut = now - STALE_AGE
        self.cache_cut, self.temp_cut = now - RECENT_KEEP, now - TEMP_KEEP

    def run(self) -> None:
        try:
            self._scan()
        except Exception as exc:
            self.q.put(("scan_error", f"{type(exc).__name__}: {exc}"))

    def _open(self, path: str, name: str, junk: str | None, in_junk: bool, no_dup: bool = False,
              keep_cut: float = 0.0) -> _Frame | None:
        try:
            return _Frame(path, name, _WinDir(path) if self.file_ids else os.scandir(path), junk, in_junk, no_dup,
                          keep_cut)
        except OSError as exc:
            self.errors += 1
            if isinstance(exc, PermissionError) and len(self.denied) < DENIED_MAX:
                self.denied.append(path)
            return None

    def _snapshot(self) -> dict:
        data = {key: sorted(h, reverse=True) for key, h in self.heaps.items()}
        data["folders"] = sorted(self.folder_heap, reverse=True)
        return data

    def _close(self, stack: list, partial: bool = False) -> None:
        frame = stack.pop()
        try:
            frame.it.close()
        except OSError:
            pass
        self.dirs += 1

        children = frame.children
        children.sort(key=lambda node: node[0], reverse=True)
        del children[MAX_CHILDREN:]
        node = [frame.size, frame.name, children]

        # a cache shows what emptying it removes: what was used recently stays (see _cache_children)
        if frame.junk and frame.size - frame.kept > 0:
            _bounded_push(self.junk[frame.junk], (frame.size - frame.kept, frame.path, frame.files - frame.kept_files,
                                                  frame.newest))

        if not stack:
            self.tree = node
            self.big_folders[frame.path] = frame.size
            return
        parent = stack[-1]
        parent.size += frame.size
        parent.files += frame.files
        if parent.keep_cut:
            parent.kept += frame.kept
            parent.kept_files += frame.kept_files
        if frame.newest > parent.newest:
            parent.newest = frame.newest
        if frame.size > 0:
            _bounded_push(self.folder_heap, (frame.size, frame.path, frame.files, frame.newest))
        if frame.size >= self.node_min:
            parent.children.append(node)
        if frame.size >= HISTORY_MIN:
            self.big_folders[frame.path] = frame.size
        if not partial and frame.size >= STALE_MIN and REAL_DATES < frame.newest < self.stale_cut:
            _bounded_push(self.stale, (frame.size, frame.path, frame.files, frame.newest))

    def _scan(self) -> None:
        root = self.root
        start = time.monotonic()
        last_progress = last_snapshot = 0.0

        # Linux: never cross into other file systems (/dev, network mounts…)
        root_dev = None
        if not IS_WIN:
            try:
                root_dev = os.stat(root).st_dev
            except OSError:
                pass

        used_bytes = None
        if is_drive_root(root):
            try:
                used_bytes = shutil.disk_usage(root).used or None
            except OSError:
                pass
        if used_bytes:
            self.node_min = max(NODE_MIN, used_bytes // 40000)

        first = self._open(root, os.path.basename(root) or root, None, False, _dup_excluded(root))
        if first is None:
            self.q.put(("scan_error", t("err_open_root")))
            return
        stack = [first]
        stopped = False

        while stack:
            if self.stop_event.is_set():
                stopped = True
                break

            now = time.monotonic()
            if now - last_progress >= PROGRESS_INTERVAL:
                last_progress = now
                fraction = min(self.total_bytes / used_bytes, 0.99) if used_bytes else None
                self.q.put(("progress", self.files, self.dirs, self.total_bytes, self.errors,
                            stack[-1].path, fraction, now - start))
            if now - last_snapshot >= SNAPSHOT_INTERVAL:
                last_snapshot = now
                self.q.put(("snapshot", self._snapshot()))

            frame = stack[-1]
            try:
                entry = next(frame.it)
            except StopIteration:
                self._close(stack)
                continue
            except OSError:
                self.errors += 1
                self._close(stack)
                continue

            try:
                if entry.is_symlink() or _is_junction(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if root_dev is not None and entry.stat(follow_symlinks=False).st_dev != root_dev:
                        continue
                    junk = None if frame.in_junk else junk_kind(entry.path, entry.name)
                    in_junk = frame.in_junk or junk is not None
                    no_dup = (frame.no_dup or in_junk or _no_dup_name(entry.name)
                              or os.path.normcase(entry.path) in _NO_DUP_ROOTS)
                    if junk == "cache":
                        keep_cut = self.temp_cut if os.path.normcase(os.path.normpath(entry.path)) in TEMP_PATHS \
                            else self.cache_cut
                    else:
                        keep_cut = frame.keep_cut
                    child = self._open(entry.path, entry.name, junk, in_junk, no_dup, keep_cut)
                    if child is not None:
                        stack.append(child)
                    continue
                st = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode):
                    continue
            except OSError:
                self.errors += 1
                continue

            # a file with hard links is counted where it is first seen, and only there. Linux says how many
            # names a file has; Windows (_WinDir) does not, so there every file is marked by its ID
            if st.st_nlink > 1 or (IS_WIN and st.st_ino and (st.st_ino & RECORD_MASK) >= RECORD_MAX):
                link = (st.st_dev, st.st_ino)
                if link in self.seen_links:
                    continue
                self.seen_links.add(link)
            elif IS_WIN and st.st_ino:
                record = st.st_ino & RECORD_MASK
                byte, bit = record >> 3, 1 << (record & 7)
                seen = self.seen_records
                if byte >= len(seen):
                    seen.extend(bytes(byte - len(seen) + 65536))
                if seen[byte] & bit:
                    continue
                seen[byte] |= bit
            path, name = entry.path, entry.name
            size = _on_disk_size(path, st)
            mtime = st.st_mtime
            self.files += 1
            self.total_bytes += size
            frame.size += size
            frame.files += 1
            if mtime > frame.newest:
                frame.newest = mtime
            if frame.keep_cut and max(mtime, _arrived(path, st)) > frame.keep_cut:
                frame.kept += size
                frame.kept_files += 1

            item = (size, path, mtime)
            _bounded_push(self.heaps["all"], item)
            ext = file_extension(name)
            category = EXT_TO_CAT.get(ext)
            if category:
                _bounded_push(self.heaps[category], item)

            if size >= self.node_min:
                frame.children.append([size, name, None])
            if size >= DUP_MIN and not frame.no_dup and not getattr(st, "st_file_attributes", 0) & _ATTR_CLOUD_PLACEHOLDER:
                self.dup_sizes.setdefault(size, []).append(path)
            if size >= OLD_FILE_MIN and REAL_DATES < mtime < self.old_cut:
                _bounded_push(self.old_files, item)
            if ext in INSTALLER_EXTS and os.path.join(os.path.normcase(os.path.dirname(path)), "") == DOWNLOADS_PREFIX:
                _bounded_push(self.installers, item)
            if (ext in DUMP_EXTS or (ext in LOG_EXTS and size >= LOG_MIN)) and _diagnostic_place(path):
                _bounded_push(self.dumps, item)

        while stack:  # only after Stop: these folders were not read to the end
            self._close(stack, partial=True)

        # whole drive: used space that no readable file accounts for (protected folders, restore points, ...)
        unseen = 0
        if used_bytes and not stopped:
            try:
                unseen = max(0, shutil.disk_usage(root).used - self.total_bytes)
            except OSError:
                pass

        self.q.put(("done", {
            "results": self._snapshot(),
            "tree": self.tree,
            "junk": self.junk,
            "installers": self.installers,
            "old_files": self.old_files,
            "dumps": self.dumps,
            "stale": self.stale,
            "dup_sizes": {s: ps for s, ps in self.dup_sizes.items() if len(ps) > 1},
            "big_folders": self.big_folders,
            "files": self.files,
            "dirs": self.dirs,
            "bytes": self.total_bytes,
            "unseen": unseen,
            "denied": self.denied,
            "errors": self.errors,
            "elapsed": time.monotonic() - start,
            "stopped": stopped,
        }))


_SAMPLE = 64 * 1024


def _quick_hash(path: str, size: int) -> bytes:
    """Fingerprint of the first, middle and last 64 KB — rules out most non-duplicates cheaply."""
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        h.update(fh.read(_SAMPLE))
        if size > 3 * _SAMPLE:
            fh.seek(size // 2)
            h.update(fh.read(_SAMPLE))
            fh.seek(size - _SAMPLE)
            h.update(fh.read(_SAMPLE))
    return h.digest()


def _full_hash(path: str, stop_event: threading.Event) -> bytes | None:
    h = hashlib.blake2b(digest_size=32)
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            if stop_event.is_set():
                return None
            h.update(chunk)
    return h.digest()


def duplicate_worker(candidates: dict[int, list[str]], out_q: queue.Queue, stop_event: threading.Event) -> None:
    """Size → quick fingerprint → full BLAKE2 hash. Hard links are not reported as duplicates."""
    groups: list = []
    total = sum(len(paths) for paths in candidates.values())
    done = 0
    last = 0.0
    stopped = False

    def progress(stage: str) -> None:
        nonlocal last
        now = time.monotonic()
        if now - last >= PROGRESS_INTERVAL:
            last = now
            out_q.put(("dup_progress", done, total, stage))

    try:
        for size in sorted(candidates, reverse=True):
            if stop_event.is_set():
                stopped = True
                break
            quick: dict[bytes, list[str]] = {}
            for path in candidates[size]:
                try:
                    if getattr(os.stat(path), "st_file_attributes", 0) & _ATTR_CLOUD_PLACEHOLDER:
                        raise OSError("online-only")
                    quick.setdefault(_quick_hash(path, size), []).append(path)
                except OSError:
                    pass
                done += 1
                progress("stage_quick")
            for same in quick.values():
                if len(same) < 2:
                    continue
                full: dict[bytes, list[str]] = {}
                for path in same:
                    progress("stage_full")
                    try:
                        digest = _full_hash(path, stop_event)
                    except OSError:
                        digest = None
                    if stop_event.is_set():
                        stopped = True
                        break
                    if digest:
                        full.setdefault(digest, []).append(path)
                for paths in full.values():
                    files, inodes = [], set()
                    for path in paths:
                        try:
                            st = os.stat(path)
                        except OSError:
                            continue
                        inode = (st.st_dev, st.st_ino)
                        if st.st_ino and inode in inodes:
                            continue
                        inodes.add(inode)
                        birth = getattr(st, "st_birthtime", None) or (st.st_ctime if IS_WIN else st.st_mtime)
                        files.append((path, st.st_mtime, birth))
                    if len(files) > 1:
                        groups.append((size, files))
                if stopped:
                    break
            if stopped:
                break
    except Exception:
        pass
    groups.sort(key=lambda g: g[0] * (len(g[1]) - 1), reverse=True)
    out_q.put(("dup_done", groups, stopped))


def _make_writable_and_retry(func, path, exc):
    """rmtree handler: clear read-only flags and retry deletions; re-raise anything else."""
    error = exc[1] if isinstance(exc, tuple) else exc
    if func not in (os.remove, os.unlink, os.rmdir) or not isinstance(error, PermissionError):
        raise error
    if not IS_WIN or os.path.islink(path):
        raise error
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def _is_link_or_junction(path: str) -> bool:
    if os.path.islink(path):
        return True
    if not IS_WIN:
        return False
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == _REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


def _remove_permanently(path: str, is_dir: bool) -> None:
    if is_dir:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_make_writable_and_retry)
        else:
            shutil.rmtree(path, onerror=_make_writable_and_retry)
    else:
        try:
            os.remove(path)
        except PermissionError:
            if not IS_WIN or os.path.islink(path):
                raise
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            os.remove(path)


def _tree_size(path: str) -> int:
    total = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_symlink() or _is_junction(entry):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            st = entry.stat(follow_symlinks=False)
                            if st.st_nlink <= 1:  # 0 on Windows, where scandir does not report it
                                total += _on_disk_size(entry.path, st)
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def _trash_many(paths: list[str]) -> int:
    """Send many items to the trash in batches; falls back to one by one. Returns failures."""
    errors = 0
    for i in range(0, len(paths), 100):
        chunk = paths[i:i + 100]
        try:
            send2trash(chunk)
            continue
        except Exception:
            pass
        for path in chunk:
            if not os.path.lexists(path):
                continue
            try:
                send2trash(path)
            except Exception:
                errors += 1
    return errors


@functools.lru_cache(maxsize=32)
def _recycle_bin_limit(drive: str) -> int | None:
    """Largest item the drive's Recycle Bin accepts in bytes: 0 when it is turned off, None if unknown."""
    try:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer") as key:
                if winreg.QueryValueEx(key, "NoRecycleFiles")[0]:
                    return 0
        except OSError:
            pass
        buffer = ctypes.create_unicode_buffer(64)
        if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive, buffer, 64):
            return None
        guid = buffer.value[buffer.value.index("{"):buffer.value.index("}") + 1]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer"
                            "\\BitBucket\\Volume\\" + guid) as key:
            try:
                if winreg.QueryValueEx(key, "NukeOnDelete")[0]:
                    return 0
            except OSError:
                pass
            return int(winreg.QueryValueEx(key, "MaxCapacity")[0]) * MB
    except (OSError, ValueError, AttributeError):
        return None


def trash_may_be_permanent(path: str, size: int) -> bool:
    """True if Windows would likely delete instead of recycle (network/removable drive or item larger than the bin)."""
    if not IS_WIN:
        return False
    full = os.path.abspath(path)
    if full.startswith("\\\\"):
        return True
    drive = os.path.splitdrive(full)[0] + "\\"
    try:
        if ctypes.windll.kernel32.GetDriveTypeW(drive) in (2, 4):  # DRIVE_REMOVABLE, DRIVE_REMOTE
            return True
        limit = _recycle_bin_limit(drive)
        if limit is not None:
            return size > limit
        return size > shutil.disk_usage(drive).total * 0.05  # default bin size ≈ 5 % of the drive
    except Exception:
        return False


RECENT_KEEP = DAY
TEMP_KEEP = 7 * DAY  # the system temp folder keeps a week, like Windows' own Disk Cleanup: an install may still need it


def _arrived(path: str, st: os.stat_result) -> float:
    """When the item got where it is: created (Windows) or last changed (Linux). A file extracted from an
    archive or copied keeps its old modified date, but this one is new."""
    born = getattr(st, "st_birthtime", None)
    return st.st_ctime if born is None else born


def _cache_children(path: str, deadline: float | None = None) -> list[str] | None:
    """What emptying a cache folder removes: everything not changed in the last day (week, for the system temp
    folder), looked at all the way down
    (a folder's own date does not change when a file deep inside it is edited). A subfolder goes whole only when
    nothing inside it is recent; otherwise only its old parts go. Unreadable parts and other file systems
    (mounted inside) are kept. None if the folder itself is unreadable."""
    cutoff = time.time() - (TEMP_KEEP if _norm(path) in TEMP_PATHS else RECENT_KEEP)
    try:
        top_dev = os.stat(path).st_dev
    except OSError:
        return None

    def collect(folder: str, depth: int, out: list) -> bool | None:
        """Add the folder's old parts to `out`; True when everything in it is old (None: unreadable)."""
        if deadline is not None and time.monotonic() > deadline:
            return False
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            return None
        all_old = True
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
                leaf = _is_link_or_junction(entry.path) or not entry.is_dir(follow_symlinks=False)
            except OSError:
                all_old = False
                continue
            recent = max(st.st_mtime, _arrived(entry.path, st)) > cutoff
            if leaf:
                if recent:
                    all_old = False
                else:
                    out.append(entry.path)
                continue
            if (not IS_WIN and st.st_dev != top_dev) or depth >= 64:
                all_old = False  # another file system mounted here, or absurdly deep: left alone
                continue
            inner: list[str] = []
            whole = collect(entry.path, depth + 1, inner)
            if whole and not recent:
                out.append(entry.path)
            else:
                all_old = False
                out.extend(inner)
        return all_old

    children: list[str] = []
    if collect(path, 0, children) is None:
        return None
    return children


def _empty_folder(path: str, permanent: bool) -> tuple[int | None, int]:
    """Delete a cache folder's contents but keep the folder and anything used recently (see _cache_children).
    Returns (remaining bytes, failures)."""
    children = _cache_children(path)
    if children is None:
        return None, 1
    errors = 0
    if permanent:
        for child in children:
            try:
                if _is_link_or_junction(child):
                    # remove the link itself, never what it points to
                    if os.path.isdir(child) and not os.path.islink(child):
                        os.rmdir(child)  # a junction is removed like an empty folder
                    else:
                        os.unlink(child)
                else:
                    _remove_permanently(child, os.path.isdir(child))
            except Exception:
                errors += 1
    else:
        errors = _trash_many(children)
    return _tree_size(path), errors


# Asking Windows "which program uses this file?" (Restart Manager) costs ~5 ms per file, too slow for a
# cache with thousands of files. So each file first gets a quick "could it be deleted right now?" probe
# (~0.15 ms), and only the files that fail it, plus programs (.exe / .dll), are named by Restart Manager.
LOCK_CHECK_MAX_FILES = 5000
LOCK_CHECK_SECONDS = 1.5
LOCK_NAME_MAX_FILES = 50
_RM_EXPLORER = 1005           # File Explorer: holds thumbnails briefly, never worth closing
_PROGRAM_EXTS = {"exe", "dll", "sys"}


def files_to_check(items: list, deadline: float | None = None) -> list[str]:
    """The files a delete would really touch, capped: whole files, folder contents, cache items past a day."""
    deadline = deadline or time.monotonic() + LOCK_CHECK_SECONDS
    files: list[str] = []
    for path, _size, is_dir in items:
        if not is_dir:
            files.append(path)
            continue
        stack = (_cache_children(path, deadline) or []) if is_cache_dir(path) else [path]
        while stack and len(files) < LOCK_CHECK_MAX_FILES and time.monotonic() < deadline:
            current = stack.pop()
            if _is_link_or_junction(current):
                continue  # never followed when deleting either
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            else:
                                files.append(entry.path)
                        except OSError:
                            pass
            except NotADirectoryError:
                files.append(current)
            except OSError:
                pass
        if len(files) >= LOCK_CHECK_MAX_FILES or time.monotonic() >= deadline:
            break
    return files[:LOCK_CHECK_MAX_FILES]


def _held_files(files: list[str], deadline: float) -> list[str]:
    """Files another program holds open so they cannot be deleted, plus program files (a running program's
    own .exe opens fine but still cannot be deleted)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    invalid = wintypes.HANDLE(-1).value
    delete_access, share_all, open_existing, no_reparse = 0x00010000, 0x7, 3, 0x00200000
    held = []
    for path in files:
        if time.monotonic() > deadline:
            break
        if file_extension(path) in _PROGRAM_EXTS:
            held.append(path)
            continue
        # asks for delete access while sharing everything: it fails only if another program opened the file
        # without allowing deletion, which is exactly when deleting it would fail; it reads nothing
        handle = k32.CreateFileW(path, delete_access, share_all, None, open_existing, no_reparse, None)
        if handle == invalid:
            if ctypes.get_last_error() in (32, 33):  # sharing / lock violation
                held.append(path)
        else:
            k32.CloseHandle(handle)
    return held


def programs_blocking(items: list) -> list[str]:
    """Names of running programs that use what is about to be deleted; empty when none or unknown."""
    try:
        deadline = time.monotonic() + LOCK_CHECK_SECONDS
        files = files_to_check(items, deadline)
        if IS_WIN:
            held = _held_files(files, deadline + 0.5)
            return programs_using(held[:LOCK_NAME_MAX_FILES])
        return _linux_programs_using(files, deadline + 2.0)
    except Exception:
        return []  # the warning is a help, never a reason to block or crash


def _real_paths(files: list[str]) -> set[str]:
    """Files as the system reports open files: symbolic links in their folders resolved (one lookup per folder)."""
    folders: dict[str, str] = {}
    out = set()
    for path in files:
        folder, name = os.path.split(path)
        if folder not in folders:
            folders[folder] = os.path.realpath(folder)
        out.add(os.path.join(folders[folder], name))
    return out


def _linux_programs_using(files: list[str], deadline: float) -> list[str]:
    """The open files of the user's own programs, read from /proc (no extra tools).
    Programs of other users are not visible."""
    if not files:
        return []
    targets = _real_paths(files)
    names: list[str] = []

    def add(name: str) -> None:
        if name and name not in names:
            names.append(name)

    own = os.getpid()
    for entry in os.scandir("/proc"):
        if time.monotonic() > deadline:
            break
        if not entry.name.isdigit() or int(entry.name) == own:
            continue
        base = entry.path
        try:
            used = {os.readlink(os.path.join(base, "exe"))}
        except OSError:
            continue
        try:
            for fd in os.scandir(os.path.join(base, "fd")):
                try:
                    used.add(os.readlink(fd.path))
                except OSError:
                    pass
            with open(os.path.join(base, "maps"), encoding="utf-8", errors="replace") as maps:
                for line in maps:
                    slash = line.find("/")
                    if slash != -1:
                        used.add(line[slash:].rstrip("\n"))
        except OSError:
            pass
        # a deleted file shows as "path (deleted)": that one is already gone, nothing to warn about
        if not used.isdisjoint(targets):
            try:
                add(os.path.basename(os.readlink(os.path.join(base, "exe"))).removesuffix(" (deleted)"))
            except OSError:
                pass
    return names


def programs_using(files: list[str]) -> list[str]:
    """Names of running programs that have any of these files open or loaded, as Windows reports them
    (the same check installers use for "close these apps"). Empty when none, or when the check is unavailable."""
    if not IS_WIN or not files:
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class UniqueProcess(ctypes.Structure):
            _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

        class ProcessInfo(ctypes.Structure):
            _fields_ = [("Process", UniqueProcess), ("strAppName", wintypes.WCHAR * 256),
                        ("strServiceShortName", wintypes.WCHAR * 64), ("ApplicationType", ctypes.c_int),
                        ("AppStatus", wintypes.ULONG), ("TSSessionId", wintypes.DWORD),
                        ("bRestartable", wintypes.BOOL)]

        rm = ctypes.WinDLL("rstrtmgr")
        rm.RmStartSession.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.LPWSTR]
        rm.RmRegisterResources.argtypes = [wintypes.DWORD, wintypes.UINT, ctypes.POINTER(wintypes.LPCWSTR),
                                           wintypes.UINT, ctypes.c_void_p, wintypes.UINT,
                                           ctypes.POINTER(wintypes.LPCWSTR)]
        rm.RmGetList.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
                                 ctypes.POINTER(ProcessInfo), ctypes.POINTER(wintypes.DWORD)]
        rm.RmEndSession.argtypes = [wintypes.DWORD]
        session = wintypes.DWORD()
        key = ctypes.create_unicode_buffer(64)
        if rm.RmStartSession(ctypes.byref(session), 0, key) != 0:
            return []
        try:
            for i in range(0, len(files), 500):
                chunk = files[i:i + 500]
                array = (wintypes.LPCWSTR * len(chunk))(*chunk)
                rm.RmRegisterResources(session, len(chunk), array, 0, None, 0, None)
            needed, count, reasons = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD()
            result = rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), None, ctypes.byref(reasons))
            if result != 234:  # ERROR_MORE_DATA means at least one program was found
                return []
            count = wintypes.UINT(needed.value + 8)
            infos = (ProcessInfo * count.value)()
            if rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons)) != 0:
                return []
            names: list[str] = []
            for info in infos[:count.value]:
                if info.ApplicationType == _RM_EXPLORER or info.Process.dwProcessId == os.getpid():
                    continue
                name = info.strAppName.strip() or info.strServiceShortName.strip() or f"PID {info.Process.dwProcessId}"
                if name not in names:
                    names.append(name)
            return names
        finally:
            rm.RmEndSession(session)
    except Exception:
        return []  # the warning is a help, never a reason to block or crash


def _describe_error(exc: BaseException, path: str = "") -> str:
    if isinstance(exc, PermissionError):
        return t("err_cfa") if path and cfa_blocks(path) else t("err_in_use")
    if isinstance(exc, FileNotFoundError):
        return t("err_missing")
    return f"{type(exc).__name__}: {exc}"


def _mounts_inside(path: str) -> bool:
    """Linux: is the folder a mount point, or is another file system mounted somewhere inside it?
    Deleting it would then reach into that other disk or network share."""
    if IS_WIN:
        return False
    if os.path.ismount(path):
        return True
    prefix = os.path.realpath(path).rstrip("/") + "/"
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                fields = line.split()
                if len(fields) > 4:
                    point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4])
                    if point.startswith(prefix):
                        return True
    except OSError:
        pass
    return False


# a folder may grow a little between the scan and the delete; much more means it is no longer what was shown
FOLDER_GROWTH_ALLOWED = 50 * MB


def _odd_windows_name(path: str) -> bool:
    """Windows drops a trailing dot or space from names, so such a path would reach a different file."""
    return IS_WIN and any(part.endswith((".", " ")) for part in os.path.splitdrive(path)[1].split(os.sep) if part)


def _moved_under(path: str, root: str | None) -> bool:
    """The item left the scanned folder, or a folder between them became a link or junction."""
    if root is None:
        return False
    root = os.path.abspath(root)
    path = os.path.abspath(path)
    if not _norm(path).startswith(os.path.join(_norm(root), "")):
        return True
    parent = os.path.dirname(path)
    while _norm(parent) != _norm(root) and len(parent) > len(root):
        if _is_link_or_junction(parent):
            return True
        parent = os.path.dirname(parent)
    return False


def delete_worker(items: list, permanent: bool, out_q: queue.Queue, root: str | None = None) -> None:
    """items: [(path, size, is_dir)]. Reports [(path, freed, is_dir, fully_removed)]."""
    entries, failed = [], []
    for index, (path, size, is_dir) in enumerate(items, start=1):
        try:
            if _odd_windows_name(path):
                failed.append((path, t("err_odd_name")))
            elif _moved_under(path, root):
                failed.append((path, t("err_changed")))
            elif not os.path.lexists(path):
                entries.append((path, 0, is_dir, True))
            elif (_is_link_or_junction(path) or os.path.isdir(path) != is_dir
                  or check_path_safety.__wrapped__(path)[0] == BLOCK or (is_dir and _mounts_inside(path))):
                failed.append((path, t("err_changed")))
            elif is_dir and is_cache_dir(path):
                before = _tree_size(path)
                remaining, errors = _empty_folder(path, permanent)
                if remaining is None:
                    failed.append((path, t("err_in_use")))
                else:
                    entries.append((path, max(0, before - remaining), True, False))
                    if errors:
                        failed.append((path, t("err_cfa") if cfa_blocks(path) else t("err_partial")))
            else:
                # measured again: results may come from an older scan, and the files may have changed since
                now = _tree_size(path) if is_dir else _on_disk_size(path, os.stat(path, follow_symlinks=False))
                if (now > size + max(size // 10, FOLDER_GROWTH_ALLOWED)) if is_dir else (now != size):
                    failed.append((path, t("err_changed")))
                else:
                    try:
                        if permanent:
                            _remove_permanently(path, is_dir)
                        else:
                            send2trash(path)
                    except Exception:
                        left = (_tree_size(path) if is_dir else now) if os.path.lexists(path) else 0
                        if now > left:
                            entries.append((path, now - left, is_dir, False))
                        raise
                    entries.append((path, now, is_dir, True))
        except Exception as exc:
            failed.append((path, _describe_error(exc, path)))
        out_q.put(("delete_progress", index, len(items), path))
    out_q.put(("delete_done", entries, failed, permanent))


def version_tuple(tag: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"[vV]?(\d+)\.(\d+)\.(\d+)", tag.strip())
    if not match:
        raise ValueError(f"not a version: {tag!r}")
    return tuple(int(part) for part in match.groups())


def fetch_latest_release(timeout: float = 10) -> tuple[str, dict | None]:
    """The newest release's version tag, and its Windows download when it can be checked: its address, size
    and SHA-256 as GitHub reports them (None otherwise). Nothing about the computer or its files is sent."""
    request = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                                            "User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read(2 * MB).decode("utf-8"))
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str):
        raise ValueError("no tag in the reply")
    version_tuple(tag)
    for item in data.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name, url, size, digest = (item.get(k) for k in ("name", "browser_download_url", "size", "digest"))
        if (isinstance(name, str) and name.lower().endswith("-windows.zip") and isinstance(url, str)
                and url.startswith(RELEASES_DOWNLOAD) and isinstance(size, int) and 0 < size <= UPDATE_MAX
                and isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
            return tag, {"url": url, "size": size, "sha256": digest[7:].lower()}
    return tag, None


# ---- updating the Windows app in place ---------------------------------------------------------------------
# Windows does not let a running program's files be deleted or overwritten, but it does let them be renamed.
# So each file of the running version becomes "name.old", the new version's file takes its name, and the app
# carries on from memory. The next start runs the new version, which deletes the .old files.

UPDATE_DIR = "_update"  # inside the app's folder: the download, the unpacked files, the list of .old files
UPDATE_MAX = 300 * MB


class UpdateError(Exception):
    """An update that stopped with everything put back; `key` says why, in the user's words."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def self_update_dir() -> str | None:
    """The folder of the Windows app (DiskSpaceAnalyzer.exe and _internal) when it can update itself;
    None when it runs from the source code, which is updated through the release page."""
    if not IS_WIN or not getattr(sys, "frozen", False):
        return None
    return os.path.dirname(os.path.abspath(sys.executable))


def download_update(asset: dict, dest: str, progress=None, cancel: threading.Event | None = None) -> None:
    """Download the release file to `dest`; UpdateError unless it is exactly the published file."""
    digest, done = hashlib.sha256(), 0
    request = urllib.request.Request(asset["url"], headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=30) as response, open(dest, "wb") as out:
        while True:
            if cancel is not None and cancel.is_set():
                raise UpdateError("upd_err_net")
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            done += len(chunk)
            if done > asset["size"]:
                raise UpdateError("upd_err_hash")
            digest.update(chunk)
            out.write(chunk)
            if progress is not None:
                progress(done / asset["size"])
    if done != asset["size"] or digest.hexdigest() != asset["sha256"]:
        raise UpdateError("upd_err_hash")


def _running_exe_name() -> str:
    """The app's exe as it is named on this computer (someone may have renamed it)."""
    return os.path.basename(sys.executable) if getattr(sys, "frozen", False) else APP_NAME + ".exe"


def _program_files(folder: str, exe: str = APP_NAME + ".exe") -> list[str]:
    """The app's own files in `folder`, relative: the exe and everything in _internal. Anything else someone
    put in the folder is not the app's, and is left alone."""
    files = [exe] if os.path.isfile(os.path.join(folder, exe)) else []
    for root, _dirs, names in os.walk(os.path.join(folder, "_internal")):
        files.extend(os.path.relpath(os.path.join(root, n), folder) for n in names if not n.endswith(".old"))
    return files


def _extract_update(zip_path: str, staging: str) -> str:
    """Unpack the download into `staging`; returns the folder holding the new exe and its _internal."""
    try:
        with zipfile.ZipFile(zip_path) as archive:
            for info in archive.infolist():
                name = info.filename.replace("\\", "/")
                parts = [p for p in name.split("/") if p not in ("", ".")]
                if name.endswith("/") or not parts:
                    continue  # a folder entry
                if name.startswith("/") or any(p == ".." or ":" in p for p in parts):
                    raise UpdateError("upd_err_bad")
                dest = os.path.join(staging, *parts)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with archive.open(info) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
    except zipfile.BadZipFile:
        raise UpdateError("upd_err_bad") from None
    roots = [root for root, _dirs, names in os.walk(staging)
             if APP_NAME + ".exe" in names and os.path.isdir(os.path.join(root, "_internal"))]
    if len(roots) != 1:
        raise UpdateError("upd_err_bad")
    return roots[0]


def _free_old_name(path: str) -> str:
    """name.old, or name.1.old when a locked name.old from an earlier update is still there."""
    candidate, n = path + ".old", 0
    while os.path.lexists(candidate):
        try:
            os.remove(candidate)
        except OSError:
            n += 1
            candidate = f"{path}.{n}.old"
    return candidate


def _update_journal(folder: str) -> str:
    return os.path.join(folder, UPDATE_DIR, "old-files.json")


def _journal_entries(folder: str) -> list[str]:
    try:
        with open(_update_journal(folder), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []


def _save_journal(folder: str, entries: list[str]) -> None:
    tmp = _update_journal(folder) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(entries, fh)
    os.replace(tmp, _update_journal(folder))


def apply_update(zip_path: str, folder: str, exe_name: str = APP_NAME + ".exe") -> None:
    """Put the downloaded version's files in place of the app in `folder`. Every old file is renamed to .old
    and listed, to be deleted once the new version has started; on any failure everything is put back.
    The new exe takes the running one's name, so shortcuts and a restart open the new version."""
    staging = os.path.join(folder, UPDATE_DIR, "new")
    renamed: list[tuple[str, str]] = []
    placed: list[str] = []
    try:
        shutil.rmtree(staging, ignore_errors=True)
        root = _extract_update(zip_path, staging)
        new_files = _program_files(root)
        for rel in _program_files(folder, exe_name):
            path = os.path.join(folder, rel)
            old = _free_old_name(path)
            os.rename(path, old)
            renamed.append((path, old))
        for rel in new_files:
            dest = os.path.join(folder, exe_name if rel == APP_NAME + ".exe" else rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(os.path.join(root, rel), dest)
            placed.append(dest)
        _save_journal(folder, _journal_entries(folder) + [os.path.relpath(old, folder) for _, old in renamed])
    except (OSError, UpdateError) as exc:
        for dest in reversed(placed):
            try:
                os.remove(dest)
            except OSError:
                pass
        for path, old in reversed(renamed):
            try:
                os.rename(old, path)
            except OSError:
                pass
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError("upd_err_files") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


UPDATE_LOCK = threading.Lock()  # the start-up clean-up and an update never touch the update folder together


def finish_update(folder: str) -> int:
    """Run by the new version once it has started: delete the old version's .old files and the folders they
    leave empty. Files still in use stay listed for the next start. Returns how many are left."""
    base = os.path.join(os.path.abspath(folder), "")
    left = []
    for rel in _journal_entries(folder):
        path = os.path.abspath(os.path.join(folder, rel))
        if not path.endswith(".old") or not path.startswith(base):
            continue  # only what an update renamed, inside the app's own folder
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError:
            left.append(rel)
    internal = os.path.join(folder, "_internal")
    for root, _dirs, _names in os.walk(internal, topdown=False):
        if root != internal:
            try:
                os.rmdir(root)  # only succeeds when empty: a folder only the old version had
            except OSError:
                pass
    if left:
        try:
            _save_journal(folder, left)
        except OSError:
            pass
    else:
        shutil.rmtree(os.path.join(folder, UPDATE_DIR), ignore_errors=True)
    return len(left)


def open_storage_settings() -> None:
    try:
        os.startfile("ms-settings:storagesense")
    except OSError:
        pass


def reveal_in_file_manager(path: str) -> None:
    path = os.path.normpath(path)
    if IS_WIN:
        explorer = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "explorer.exe")
        subprocess.Popen(f'"{explorer}" /select,"{path}"')
    else:
        subprocess.Popen(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)])


def list_drives() -> list[tuple[str, str]]:
    candidates: list[str] = []
    if IS_WIN:
        try:
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            candidates = [f"{chr(65 + i)}:\\" for i in range(26) if mask & (1 << i)]
        except Exception:
            candidates = [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
    else:
        candidates = ["/"]

        def folders(base: str) -> list[str]:
            try:
                return [full for name in sorted(os.listdir(base))
                        if os.path.isdir(full := os.path.join(base, name)) and not os.path.islink(full)]
            except OSError:
                return []

        candidates += folders("/mnt")
        for base in ("/media", "/run/media"):
            for full in folders(base):
                candidates += [full] if os.path.ismount(full) else [m for m in folders(full) if os.path.ismount(m)]
    # each drive is asked in its own thread: a disconnected network drive can take half a minute to answer,
    # and the window must not wait for it. A drive that has not answered in time is listed without its sizes.
    sizes: dict[str, object] = {}

    def measure(path: str) -> None:
        try:
            sizes[path] = shutil.disk_usage(path)
        except OSError:
            sizes[path] = None
    threads = [threading.Thread(target=measure, args=(p,), daemon=True) for p in candidates]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + 2
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    answered = dict(sizes)
    drives = []
    for path in candidates:
        if path not in answered:
            drives.append((path, path))
        elif answered[path] is not None:
            usage = answered[path]
            drives.append((f"{path}    {human_size(usage.free)} / {human_size(usage.total)}", path))
    home = os.path.expanduser("~")
    drives.append((f"⌂  {home}", home))
    return drives


TREE_COLORS = {
    "Dark": dict(bg="#1a1e24", fg="#e6e9ee", odd="#1a1e24", head="#1f242b", head_active="#272d35",
                 head_fg="#8d97a5", sel="#3d6b79", checked="#16352a", block="#ff8a80", warn="#ffd180",
                 grp_a="#1a1e24", grp_b="#232931", keeper="#ffd54f", muted="#8d97a5"),
    "Light": dict(bg="#e3e3e3", fg="#1c2330", odd="#e3e3e3", head="#d6d9dd", head_active="#cbcfd5",
                  head_fg="#4f5967", sel="#487B8B", checked="#cfe6d7", block="#c62828", warn="#b26a00",
                  grp_a="#e3e3e3", grp_b="#d6d9dd", keeper="#8a5f00", muted="#4f5967"),
}
CAT_COLORS = {"video": "#e5534b", "image": "#a371f7", "archive": "#f0883e", "program": "#4c8eda",
              "audio": "#2ea898", "document": "#7cb342", None: "#6e7781"}
FOLDER_PALETTE = ["#3f6fb5", "#2b8a8a", "#5a8f3c", "#a8812b", "#9c4f8f", "#7058a3", "#3d8fb8", "#a65e3c"]
OTHER_COLOR = "#4a5058"
BG = ("#d8dbdf", "#111418")
SURFACE = ("#e3e3e3", "#1a1e24")  # light mode stays dim: white glares
SURFACE_2 = ("#d6d9dd", "#22272e")
SIDEBAR = ("#d0d4d9", "#15181d")
BORDER = ("#c2c7ce", "#2b3139")
HOVER = ("#c8ced6", "#1f242b")
TEXT = ("#1c2330", "#e6e9ee")
MUTED = ("#4f5967", "#8d97a5")
ACCENT = ("#3d6d7c", "#86b8c6")
ACCENT_BTN = ("#487B8B", "#487B8B")
ACCENT_BTN_HOVER = ("#3c6876", "#3c6876")
ACCENT_SOFT = ("#c4d9df", "#1e353c")
GOOD = ("#15803d", "#4ade80")
BAR_FREEABLE = ("#34c26a", "#4ade80")
DANGER = ("#c62828", "#f07167")
DANGER_SOFT = ("#eed8d8", "#3a2023")
SIDEBAR_WIDTH = 280
SEGMENT_STYLE = dict(fg_color=SURFACE_2, unselected_color=SURFACE_2, unselected_hover_color=HOVER,
                     selected_color=("#b6d0d8", "#2f5560"), selected_hover_color=("#a5c4cd", "#376470"),
                     text_color=TEXT)

_VARIABLE_FONT: bool | None = None


def ui_font_family() -> str:
    """Windows 11's newer UI font for English; Arabic keeps Segoe UI, which has the Arabic letters."""
    global _VARIABLE_FONT
    if IS_WIN and LANG == "en":
        if _VARIABLE_FONT is None:
            try:
                _VARIABLE_FONT = "Segoe UI Variable Text" in tkfont.families()
            except tk.TclError:
                return FONT_FAMILY
        if _VARIABLE_FONT:
            return "Segoe UI Variable Text"
    return FONT_FAMILY


def shade(color: str, factor: float) -> str:
    """factor < 0 darkens, factor > 0 lightens."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    if factor < 0:
        r, g, b = (int(c * (1 + factor)) for c in (r, g, b))
    else:
        r, g, b = (int(c + (255 - c) * factor) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


class RtlText(ctk.CTkFrame):
    """One-line label that renders mixed Arabic / Latin text correctly (one label per direction run)."""

    def __init__(self, master, font, text_color=None, height: int = 24, **kwargs):
        super().__init__(master, fg_color="transparent", height=height, **kwargs)
        self._font = font
        self._color = text_color
        self._height = height
        self._labels: list = []
        self._text = None

    def set_color(self, color) -> None:
        self._color = color
        for label in self._labels:
            label.configure(text_color=color)

    def parts(self) -> list:
        return [self, *self._labels]

    def set(self, text: str) -> None:
        if text == self._text:
            return
        self._text = text
        if is_rtl():
            segments, side = split_bidi_segments(text), "right"
        else:
            segments, side = [(text, 0)], "left"
        if _BIDI is not None:
            segments = [(visual(seg), gap) for seg, gap in segments]
        while len(self._labels) < len(segments):
            label = ctk.CTkLabel(self, text="", font=self._font, height=self._height, width=0, **_VISUAL_DONE)
            if self._color:
                label.configure(text_color=self._color)
            self._labels.append(label)
        for index, label in enumerate(self._labels):
            if index < len(segments):
                seg, gap = segments[index]
                label.configure(text=seg, **_VISUAL_DONE)
                label.pack(side=side, padx=(max(gap, 1) * 4, 0) if side == "right" else 0)
            else:
                label.pack_forget()


def squarify(sizes: list[float], x: float, y: float, w: float, h: float) -> list[tuple]:
    """Squarified treemap layout (Bruls et al.). `sizes` must be sorted descending."""
    rects: list[tuple] = []
    total = sum(sizes)
    if total <= 0 or w <= 0 or h <= 0:
        return [(x, y, 0, 0)] * len(sizes)
    scale = w * h / total
    areas = [s * scale for s in sizes]

    def worst(row: list[float], side: float) -> float:
        s = sum(row)
        return max(side * side * max(row) / (s * s), (s * s) / (side * side * min(row)))

    i = 0
    while i < len(areas):
        side = min(w, h)
        if side <= 0:
            rects.extend([(x, y, 0, 0)] * (len(areas) - i))
            break
        row = [areas[i]]
        i += 1
        while i < len(areas) and worst(row + [areas[i]], side) <= worst(row, side):
            row.append(areas[i])
            i += 1
        s = sum(row)
        if w >= h:
            col_w = s / h
            yy = y
            for a in row:
                rects.append((x, yy, col_w, a / col_w))
                yy += a / col_w
            x += col_w
            w -= col_w
        else:
            row_h = s / w
            xx = x
            for a in row:
                rects.append((xx, y, a / row_h, row_h))
                xx += a / row_h
            y += row_h
            h -= row_h
    return rects


class TreemapView(ctk.CTkFrame):

    HEADER = 18
    MAX_DEPTH = 3
    MAX_TILES = 150

    def __init__(self, master, app: "DiskAnalyzerApp"):
        super().__init__(master, corner_radius=12)
        self.app = app
        self.stack: list[tuple] = []
        self.tiles: list[tuple] = []
        self.selected: tuple | None = None
        self._redraw_job = None
        self._hover = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        s, e = app.start_side, app.end_side

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        self.up_btn = ctk.CTkButton(bar, text=t("map_up"), width=90, font=app._font(12), command=self.go_up,
                                    fg_color="transparent", border_width=1, border_color=BORDER, hover_color=HOVER,
                                    text_color=TEXT, text_color_disabled=("gray70", "gray40"))
        self.up_btn.pack(side=s)
        self.crumb = ctk.CTkLabel(bar, text="", font=app._font(12, "bold"))
        self.crumb.pack(side=s, padx=10)
        ctk.CTkLabel(bar, text=t("map_hint"), font=app._font(11), text_color=("gray40", "gray60")).pack(side=e)

        self.map_canvas = tk.Canvas(self, highlightthickness=0, bd=0)
        self.map_canvas.grid(row=1, column=0, sticky="nsew", padx=10)
        self.info = RtlText(self, font=app._font(12), height=24)
        self.info.grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 0))

        legend = ctk.CTkFrame(self, fg_color="transparent")
        legend.grid(row=3, column=0, sticky="ew", padx=12, pady=(2, 8))
        entries = [(FOLDER_PALETTE[0], t("legend_folders"))] + \
                  [(CAT_COLORS[k], t("cat_" + k)) for k in CATEGORIES] + [(OTHER_COLOR, t("map_other"))]
        for color, text in entries:
            ctk.CTkFrame(legend, width=12, height=12, corner_radius=3, fg_color=color).pack(side=s, padx=(8, 3))
            ctk.CTkLabel(legend, text=text, font=app._font(11)).pack(side=s)

        self.map_canvas.bind("<Configure>", lambda e: self.schedule_redraw())
        self.map_canvas.bind("<Motion>", self._on_motion)
        self.map_canvas.bind("<Leave>", lambda e: self.map_canvas.itemconfigure("hover", state="hidden"))
        self.map_canvas.bind("<Button-1>", self._on_click)
        self.map_canvas.bind("<Double-1>", self._on_double)
        self.map_canvas.bind("<Button-3>", self._on_right)
        self.map_canvas.bind("<BackSpace>", lambda e: self.go_up())

    def set_tree(self, node: list | None, path: str | None) -> None:
        self.stack = [(node, path)] if node else []
        self.selected = None
        self.schedule_redraw()

    def after_deletion(self) -> None:
        while len(self.stack) > 1 and not os.path.isdir(self.stack[-1][1]):
            self.stack.pop()
        if self.selected and not os.path.lexists(self.selected[0]):
            self.selected = None
        self.schedule_redraw()

    def go_up(self) -> None:
        if len(self.stack) > 1:
            self.stack.pop()
            self.selected = None
            self.redraw()

    def schedule_redraw(self) -> None:
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(120, self.redraw)

    def redraw(self) -> None:
        self._redraw_job = None
        if not self.winfo_exists():  # widget destroyed by a language switch
            return
        c = self.map_canvas
        colors = TREE_COLORS[ctk.get_appearance_mode()]
        c.delete("all")
        c.configure(bg=colors["bg"])
        self.tiles = []
        w, h = c.winfo_width(), c.winfo_height()
        if not self.stack or w < 50 or h < 50:
            c.create_text(w / 2, h / 2, text=visual(t("map_empty")), fill=colors["fg"], font=(ui_font_family(), 13))
            self.crumb.configure(text="")
            self.up_btn.configure(state="disabled")
            return
        node, path = self.stack[-1]
        self.crumb.configure(text=f"{shorten_middle(path, 80)}   ({human_size(node[0])})")
        self.up_btn.configure(state="normal" if len(self.stack) > 1 else "disabled")
        self._draw_node(node, path, 2, 2, w - 4, h - 4, 0, None, colors["bg"])
        c.create_rectangle(0, 0, 0, 0, outline="#ffffff", width=2, state="hidden", tags="hover")
        self.redraw_marks()

    def _draw_node(self, node: list, path: str, x: float, y: float, w: float, h: float,
              depth: int, base: str | None, bg: str) -> None:
        c = self.map_canvas
        children = [ch for ch in (node[2] or []) if ch[0] > 0]
        shown = children[:self.MAX_TILES]
        rest = node[0] - sum(ch[0] for ch in shown)
        entries = [(ch[0], ch) for ch in shown]
        if rest > 0:
            entries.append((rest, None))
        entries.sort(key=lambda e: e[0], reverse=True)
        rects = squarify([e[0] for e in entries], x, y, w, h)

        for index, ((size, child), (rx, ry, rw, rh)) in enumerate(zip(entries, rects)):
            if rw < 2 or rh < 2:
                continue
            x0, y0, x1, y1 = rx, ry, rx + rw, ry + rh
            if child is None:
                c.create_rectangle(x0, y0, x1, y1, fill=OTHER_COLOR, outline=bg)
                self._tile_label(x0, y0, rw, rh, t("map_other"), size)
                self.tiles.append((x0, y0, x1, y1, None, path, False, size))
                continue

            child_path = os.path.join(path, child[1])
            is_dir = child[2] is not None
            if is_dir:
                color = shade(base, 0.12) if base else FOLDER_PALETTE[index % len(FOLDER_PALETTE)]
            else:
                color = CAT_COLORS.get(EXT_TO_CAT.get(file_extension(child[1])), CAT_COLORS[None])
            self.tiles.append((x0, y0, x1, y1, child, child_path, is_dir, size))

            if is_dir and depth < self.MAX_DEPTH and rw > 70 and rh > 46:
                c.create_rectangle(x0, y0, x1, y1, fill=shade(color, -0.45), outline=bg)
                c.create_rectangle(x0, y0, x1, y0 + self.HEADER, fill=shade(color, -0.15), outline="")
                self._text(x0 + 4, y0 + 2, rw - 8, f"{child[1]}  {human_size(size)}", bold=True)
                self._draw_node(child, child_path, x0 + 2, y0 + self.HEADER, rw - 4, rh - self.HEADER - 2,
                           depth + 1, color, shade(color, -0.45))
            else:
                c.create_rectangle(x0, y0, x1, y1, fill=color, outline=bg)
                self._tile_label(x0, y0, rw, rh, child[1], size)

    def _text(self, x: float, y: float, width: float, text: str, bold: bool = False) -> None:
        max_chars = int(width / 6.5)
        if max_chars < 3:
            return
        if len(text) > max_chars:
            text = text[:max_chars - 1] + "…"
        self.map_canvas.create_text(x, y, text=visual(text), anchor="nw", fill="#ffffff",
                                font=(ui_font_family(), 9, "bold" if bold else "normal"))

    def _tile_label(self, x0: float, y0: float, w: float, h: float, name: str, size: int) -> None:
        if w > 40 and h > 16:
            self._text(x0 + 4, y0 + 2, w - 8, name)
        if w > 40 and h > 32:
            self._text(x0 + 4, y0 + 17, w - 8, human_size(size))

    def redraw_marks(self) -> None:
        c = self.map_canvas
        c.delete("mark")
        for x0, y0, x1, y1, node, path, _, _ in self.tiles:
            if node is not None and path in self.app.checked:
                c.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y1 - 1, outline="#4caf50", width=3, tags="mark")
        if self.selected:
            for x0, y0, x1, y1, node, path, _, _ in self.tiles:
                if node is not None and path == self.selected[0]:
                    c.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y1 - 1, outline="#ffd54f", width=3, tags="mark")
        c.tag_raise("hover")

    def _tile_at(self, x: int, y: int) -> tuple | None:
        for tile in reversed(self.tiles):
            if tile[0] <= x <= tile[2] and tile[1] <= y <= tile[3]:
                return tile
        return None

    def _on_motion(self, event) -> None:
        tile = self._tile_at(event.x, event.y)
        if not tile or not self.stack:
            return
        x0, y0, x1, y1, node, path, _, size = tile
        self.map_canvas.coords("hover", x0 + 1, y0 + 1, x1 - 1, y1 - 1)
        self.map_canvas.itemconfigure("hover", state="normal")
        if tile != self._hover:
            self._hover = tile
            current = self.stack[-1][0][0] or 1
            name = t("map_other") if node is None else (os.path.basename(path) or path)
            self.info.set(t("map_info", name=name, size=human_size(size), pct=f"{size * 100 / current:.1f}"))

    def _on_click(self, event) -> None:
        self.map_canvas.focus_set()
        tile = self._tile_at(event.x, event.y)
        if tile and tile[4] is not None:
            self.selected = (tile[5], tile[7], tile[6])
            self.redraw_marks()

    def _on_double(self, event) -> None:
        tile = self._tile_at(event.x, event.y)
        if not tile or tile[4] is None:
            return
        if tile[6]:
            self.stack.append((tile[4], tile[5]))
            self.selected = None
            self.redraw()
        else:
            self.app._open_location()

    def _on_right(self, event) -> None:
        tile = self._tile_at(event.x, event.y)
        if tile and tile[4] is not None:
            self.selected = (tile[5], tile[7], tile[6])
            self.redraw_marks()
            self.app.context_menu.tk_popup(event.x_root, event.y_root)


Row = namedtuple("Row", "size path is_dir info mtime group keeper", defaults=(None, 0, False))

COLUMNS = ("check", "name", "size", "info", "modified", "path")
VIEW_KEYS = ["summary", "files", "folders", "map", "dups"]
SAFE_KEYS = ["cache", "dumps", "installers", "dev", "dups"]
SAFE_DEFAULTS: set[str] = set()  # nothing is ticked for the user: they choose what to delete
KNOWN_MIN = 200 * MB
SCAN_CACHE = "last_scan.json"
INSIGHT_ORDER = ["growth", "cache", "dev", "dups", "installers", "stale", "old", "dumps"]
CHECK_ON, CHECK_OFF = "☑", "☐"
EXPAND_MAX = 200
TREE_CELL_PAD = 4  # pixels between a table cell's edge and its text (ttk "clam" theme)


class DiskAnalyzerApp(ctk.CTk):

    def __init__(self) -> None:
        super().__init__()
        self.settings = {k: v for k, v in load_settings().items() if isinstance(v, str)}
        set_language(self.settings.get("language") or detect_language())
        ctk.set_appearance_mode(self.settings.get("theme", "dark"))
        scale = ctk.ScalingTracker.get_window_scaling(self)
        screen_w, screen_h = self.winfo_screenwidth() / scale, self.winfo_screenheight() / scale
        width, height = min(1440, int(screen_w * 0.92)), min(880, int(screen_h * 0.85))
        self.geometry(f"{width}x{height}")
        self.minsize(min(1150, width), min(700, height))

        self.msg_q: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self.busy: str | None = None
        self._update_started = False  # once an update starts, the start-up clean-up stops for good
        self.scan_root: str | None = None
        self.scan_info: dict | None = None
        self.results: dict[str, list] = self._empty_results()
        self.tree_root: list | None = None
        self.dup_sizes: dict = {}
        self.dup_groups: list | None = None
        self.insights: dict[str, dict] = {}
        self.checked: dict[str, list] = {}
        self.iid_rows: dict[str, Row] = {}
        # (top-level row path, folder path): the same folder can be listed twice, and each copy opens on its own
        self.expanded: set[tuple[str, str]] = set()
        self._arrow_rows: dict[str, tuple[int, tuple[str, str]]] = {}  # iid -> (depth, expand key)
        self.scanned_bytes = self.scanned_files = self.skipped = self.freed_bytes = 0
        self.view = "summary"
        self._history: list[str] = []
        self._future: list[str] = []
        self._summary_vars: dict[str, tk.BooleanVar] = {}
        self.filter_key = "all"
        self.sort_col, self.sort_reverse = "size", True
        self._search_text = ""
        self._search_job = None
        self._status: tuple[str, dict] = ("status_idle", {})
        self._progress = (0.0, "determinate")
        self._drives: dict[str, str] = {}

        drives = list_drives()
        last = self.settings.get("last_path")
        self.path_var = tk.StringVar(value=last if last and os.path.isdir(last) else drives[0][1])

        self._set_icon()
        self._build_ui()
        self._load_scan_cache()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_shortcuts()
        self.after(UI_POLL_MS, self._poll_queue)
        self._updated_to: str | None = None  # a version already put in place, waiting for a restart
        if self_update_dir():
            self.after(3000, self._clean_old_version)


    def _set_icon(self) -> None:
        try:
            if IS_WIN:
                self.iconbitmap(resource_path("icon.ico"))
            else:
                self._icon_image = tk.PhotoImage(file=resource_path("icon.png"))
                self.iconphoto(True, self._icon_image)
        except (tk.TclError, OSError):
            pass  # a missing icon file must never stop the app

    @staticmethod
    def _empty_results() -> dict[str, list]:
        results = {key: [] for key in FILTER_KEYS}
        results["folders"] = []
        return results

    def _font(self, size: int = 13, weight: str = "normal") -> ctk.CTkFont:
        return ctk.CTkFont(family=ui_font_family(), size=size, weight=weight)

    @property
    def start_side(self) -> str:
        return "right" if is_rtl() else "left"

    @property
    def end_side(self) -> str:
        return "left" if is_rtl() else "right"

    def _ordered(self, seq) -> list:
        return list(reversed(seq)) if is_rtl() else list(seq)


    def _build_ui(self) -> None:
        self.title(f"{t('app_title')}   v{APP_VERSION}")
        self.configure(fg_color=BG)
        side_col, body_col = (1, 0) if is_rtl() else (0, 1)
        self.grid_columnconfigure(body_col, weight=1)
        self.grid_columnconfigure(side_col, weight=0)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar(side_col)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=0, column=body_col, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(3, weight=1)
        self._build_top_bar()
        self._build_progress()
        self._build_header()
        self._build_main()
        self._build_bottom_bar()
        self._build_context_menu()
        self._apply_tree_style()
        self._render_status()
        self._restore_progress()
        self._render_insights()
        self._show_view_widgets()
        self._refresh_view()
        self._update_summary()
        self._set_buttons_state()

    def _rebuild_ui(self) -> None:
        """Language switch: rebuild every widget, keep all data and selections."""
        for widget in self.winfo_children():
            widget.destroy()
        self._build_ui()
        if self._search_text:
            self.search_entry.insert(0, self._search_text)

    def _logo_image(self):
        scale = ctk.ScalingTracker.get_window_scaling(self) if hasattr(ctk, "ScalingTracker") else 1.0
        try:
            return tk.PhotoImage(master=self, file=resource_path("logo_48.png" if scale >= 1.25 else "logo_32.png"))
        except (tk.TclError, OSError):
            return None

    def _build_sidebar(self, column: int) -> None:
        s = self.start_side
        anchor = "e" if is_rtl() else "w"
        side = ctk.CTkFrame(self, width=SIDEBAR_WIDTH, corner_radius=0, fg_color=SIDEBAR)
        side.grid(row=0, column=column, sticky="nsew")
        side.pack_propagate(False)

        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 16))
        self._logo = self._logo_image()
        if self._logo is not None:
            self._logo_label = tk.Label(brand, image=self._logo, borderwidth=0, highlightthickness=0,
                                        bg=self._apply_appearance_mode(SIDEBAR))
            self._logo_label.pack(side=s)
        ctk.CTkLabel(brand, text=t("app_title"), font=self._font(15, "bold"), text_color=TEXT).pack(side=s, padx=10)

        settings = ctk.CTkFrame(side, fg_color="transparent")
        settings.pack(side="bottom", fill="x", padx=16, pady=(8, 16))
        self.update_btn = ctk.CTkButton(settings, text=self._update_label(), font=self._font(12), height=30,
                                        corner_radius=8, fg_color="transparent", border_width=1, border_color=BORDER,
                                        hover_color=HOVER, text_color=TEXT, text_color_disabled=MUTED,
                                        command=self._check_updates)
        self.update_btn.pack(fill="x", pady=(0, 12))
        self.theme_switch = ctk.CTkSwitch(settings, text=t("dark_mode"), font=self._font(12), text_color=TEXT,
                                          progress_color=ACCENT_BTN, command=self._toggle_theme)
        if ctk.get_appearance_mode() == "Dark":
            self.theme_switch.select()
        self.theme_switch.pack(anchor=anchor, pady=(0, 10))
        self.lang_seg = ctk.CTkSegmentedButton(settings, values=self._ordered(["English", "العربية"]),
                                               font=self._font(12), command=self._on_language,
                                               **SEGMENT_STYLE)
        self.lang_seg.set("العربية" if is_rtl() else "English")
        self.lang_seg.pack(fill="x")
        ctk.CTkLabel(settings, text="CH3-0x", font=self._font(10), text_color=MUTED, height=16).pack(pady=(10, 0))

        self._nav_rows: dict[str, dict] = {}
        for key in VIEW_KEYS:
            self._nav_rows[key] = self._nav_item(side, t("view_" + key), "", lambda k=key: self._set_view(k))
        ctk.CTkLabel(side, text=t("nav_suggestions"), font=self._font(12, "bold"), text_color=MUTED,
                     anchor=anchor).pack(fill="x", padx=24, pady=(20, 4))
        self.nav_insights = ctk.CTkScrollableFrame(side, fg_color=SIDEBAR, corner_radius=0,
                                                   scrollbar_button_color=SIDEBAR, scrollbar_button_hover_color=BORDER)
        self.nav_insights.pack(fill="both", expand=True)

    def _nav_item(self, parent, title: str, size_text: str, command, padx: int = 10) -> dict:
        row = ctk.CTkFrame(parent, fg_color=SIDEBAR, corner_radius=8)
        row.pack(fill="x", padx=padx, pady=1)
        size_label = ctk.CTkLabel(row, text=size_text, font=self._font(12), text_color=MUTED, height=34)
        size_label.pack(side=self.end_side, padx=10)
        title_label = RtlText(row, font=self._font(13 if IS_WIN else 12), text_color=TEXT, height=34)
        title_label.set(title)
        title_label.pack(side=self.start_side, padx=12)
        item = {"row": row, "title": title_label, "size": size_label, "active": False}

        def paint(color) -> None:
            row.configure(fg_color=color)
            title_label.configure(fg_color=color)

        def pointer_inside() -> bool:
            widget = row.winfo_containing(*row.winfo_pointerxy())
            while widget is not None:
                if widget is row:
                    return True
                widget = getattr(widget, "master", None)
            return False

        def on_enter(_event=None):
            if not item["active"]:
                paint(HOVER)

        def on_leave(_event=None):
            if not item["active"] and not pointer_inside():
                paint(SIDEBAR)

        for widget in (row, size_label, *title_label.parts()):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", lambda _e: command())
        item["paint"] = paint
        return item

    def _style_nav_item(self, item: dict, active: bool) -> None:
        item["active"] = active
        item["paint"](ACCENT_SOFT if active else SIDEBAR)
        item["title"].set_color(ACCENT if active else TEXT)
        item["size"].configure(text_color=ACCENT if active else MUTED)

    def _build_top_bar(self) -> None:
        s, e = self.start_side, self.end_side
        bar = ctk.CTkFrame(self.body, corner_radius=14, fg_color=SURFACE, border_width=1, border_color=BORDER)
        bar.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=12)
        secondary = dict(fg_color="transparent", border_width=1, border_color=BORDER, hover_color=HOVER,
                         text_color=TEXT, height=34, font=self._font(13))

        ctk.CTkLabel(row, text=t("scope"), font=self._font(12), text_color=MUTED).pack(side=s, padx=(4, 8))
        self._drives = dict(list_drives())
        self.drive_menu = ctk.CTkOptionMenu(row, values=list(self._drives), command=self._on_drive_selected,
                                            width=240, height=34, font=self._font(), dropdown_font=self._font(),
                                            fg_color=SURFACE_2, button_color=SURFACE_2, button_hover_color=HOVER,
                                            text_color=TEXT)
        label = next((lbl for lbl, p in self._drives.items() if p == self.path_var.get()), None)
        self.drive_menu.set(label or next(iter(self._drives)))
        self.drive_menu.pack(side=s, padx=4)

        self.start_btn = ctk.CTkButton(row, text=t("start"), width=130, height=34, font=self._font(13, "bold"),
                                       fg_color=ACCENT_BTN, hover_color=ACCENT_BTN_HOVER, text_color="#ffffff",
                                       command=self._start_scan)
        self.start_btn.pack(side=e, padx=4)
        self.stop_btn = ctk.CTkButton(row, text=t("stop"), width=90, command=self._stop, **secondary)
        self.stop_btn.pack(side=e, padx=4)
        self.browse_btn = ctk.CTkButton(row, text=t("browse"), width=110, command=self._browse_folder, **secondary)
        self.browse_btn.pack(side=e, padx=4)

        self.path_entry = ctk.CTkEntry(row, textvariable=self.path_var, font=self._font(), height=34,
                                       fg_color=SURFACE_2, border_color=BORDER, text_color=TEXT)
        self.path_entry.pack(side=s, padx=4, fill="x", expand=True)

    def _build_header(self) -> None:
        head = ctk.CTkFrame(self.body, fg_color="transparent")
        head.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 8))
        back_icon, forward_icon = ("→", "←") if is_rtl() else ("←", "→")
        arrow_style = dict(width=32, height=32, font=self._font(16, "bold"), fg_color="transparent", border_width=1,
                           border_color=BORDER, hover_color=HOVER, corner_radius=16,
                           text_color=TEXT, text_color_disabled=("gray75", "gray35"))
        self.back_btn = ctk.CTkButton(head, text=back_icon, command=self._go_back, **arrow_style)
        self.forward_btn = ctk.CTkButton(head, text=forward_icon, command=self._go_forward, **arrow_style)
        self.page_title = RtlText(head, font=self._font(20, "bold"), text_color=TEXT, height=36)

        self._filter_labels = {t("cat_" + k): k for k in FILTER_KEYS}
        self.filter_seg = ctk.CTkSegmentedButton(head, values=self._ordered([t("cat_" + k) for k in FILTER_KEYS]),
                                                 command=self._on_filter, font=self._font(12), height=30,
                                                 **SEGMENT_STYLE)
        self.filter_seg.set(t("cat_" + self.filter_key))

        self.search_entry = ctk.CTkEntry(head, font=self._font(), height=32, placeholder_text=visual(t("search_ph")),
                                         fg_color=SURFACE, border_color=BORDER, text_color=TEXT, width=220)
        self.search_entry.bind("<KeyRelease>", self._on_search_key)

        # sized for the longer of its two labels so the header does not shift when it toggles
        font = self._font(12)
        width = max(font.measure(visual(t(k))) for k in ("btn_select_all", "btn_unselect_all")) + 28
        self.select_all_btn = ctk.CTkButton(head, text=t("btn_select_all"), command=self._toggle_all_visible,
                                            **{**arrow_style, "font": font, "width": width})

        cells = [(self.back_btn, (0, 4)), (self.forward_btn, (0, 12)), (self.page_title, (0, 16)),
                 (self.filter_seg, (0, 12)), (self.select_all_btn, (0, 12)), (self.search_entry, (0, 0))]
        if is_rtl():
            cells = [(w, (p[1], p[0])) for w, p in reversed(cells)]
        for column, (widget, pad) in enumerate(cells):
            widget.grid(row=0, column=column, padx=pad, sticky="ew" if widget is self.search_entry else "")
        title_col = [w for w, _ in cells].index(self.page_title)
        head.grid_columnconfigure(title_col, weight=1)
        self.page_title.grid_configure(sticky="e" if is_rtl() else "w")

        search_col, search_pad = next((c, p) for c, (w, p) in enumerate(cells) if w is self.search_entry)

        def fit(_event=None) -> None:
            # on narrow windows the search box gives up width first, then moves to its own line,
            # so the title and buttons are never clipped
            if not head.winfo_exists():
                return
            head.update_idletasks()  # a new page title is only measured once pending layout has run
            scale = ctk.ScalingTracker.get_widget_scaling(head)
            used = sum(w.winfo_reqwidth() + sum(p) * scale for w, p in cells
                       if w is not self.search_entry and w.winfo_manager())
            room = (head.winfo_width() - used) / scale
            width = int(min(220, max(90, room)))
            if width != self.search_entry.cget("width"):
                self.search_entry.configure(width=width)
            if self.search_entry.winfo_manager():
                wrap = room < 90
                if wrap != (str(self.search_entry.grid_info().get("row")) == "1"):
                    if wrap:
                        self.search_entry.grid(row=1, column=0, columnspan=len(cells), padx=0, pady=(8, 0))
                    else:
                        self.search_entry.grid(row=0, column=search_col, columnspan=1, padx=search_pad, pady=0)

        head.bind("<Configure>", fit, add="+")
        self._fit_header = fit

    def _page_title(self) -> str:
        if self.view in VIEW_KEYS:
            return t("view_" + self.view)
        key = self.view.split(":", 1)[1]
        return t(f"{key}_t") if key.startswith("kf_") else t(f"ins_{key}_t")

    def _build_progress(self) -> None:
        frame = ctk.CTkFrame(self.body, fg_color="transparent")
        frame.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 2))
        frame.grid_columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(frame, height=6, mode="determinate", progress_color=ACCENT_BTN,
                                           fg_color=BORDER)
        self.progress.set(0)
        self.progress.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.status_label = RtlText(frame, font=self._font(12), text_color=MUTED, height=22)
        self.status_label.grid(row=1, column=0, sticky="ew")

    def _build_main(self) -> None:
        content = ctk.CTkFrame(self.body, fg_color="transparent")
        content.grid(row=3, column=0, sticky="nsew", padx=16, pady=0)
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)
        panel = dict(corner_radius=14, fg_color=SURFACE, border_width=1, border_color=BORDER)
        self.summary_view = ctk.CTkScrollableFrame(content, **panel)
        self.summary_view.grid(row=0, column=0, sticky="nsew")
        self.table_frame = self._build_table(content)
        self.table_frame.configure(**panel)
        self.table_frame.grid(row=0, column=0, sticky="nsew")
        self.map_view = TreemapView(content, self)
        self.map_view.configure(**panel)
        self.map_view.grid(row=0, column=0, sticky="nsew")
        if self.tree_root is not None:
            self.map_view.set_tree(self.tree_root, self.scan_root)

    def _build_table(self, parent) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(parent, corner_radius=12)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        self.explain = ctk.CTkFrame(frame, corner_radius=10, fg_color=SURFACE_2)
        self._explain_key = None

        self.tree = ttk.Treeview(frame, columns=COLUMNS, show="headings", style="Disk.Treeview",
                                 selectmode="extended")
        # the same column order in both languages: tick box, arrow, icon and name stay together on the left,
        # and paths read left to right as they are written
        self._display_cols = list(COLUMNS)
        self.tree.configure(displaycolumns=self._display_cols)
        widths = {"check": (44, False, "center"), "name": (250, True, "w"), "size": (100, False, "center"),
                  "info": (125, False, "center"), "modified": (100 if IS_WIN else 112, False, "center"), "path": (340, True, "w")}
        for col in COLUMNS:
            width, stretch, anchor = widths[col]
            self.tree.heading(col, command=lambda c=col: self._on_heading_click(c))
            self.tree.column(col, width=width, minwidth=40, stretch=stretch, anchor=anchor)

        vsb = ctk.CTkScrollbar(frame, orientation="vertical", command=self.tree.yview)
        hsb = ctk.CTkScrollbar(frame, orientation="horizontal", command=self.tree.xview)
        self._icon_rows: dict[str, tuple] = {}  # row -> (pixels before its icon: indent and arrow, "folder" or "file")
        self._icon_labels: list[tk.Label] = []
        self._icons_job = None

        def scrolled(bar, first, last) -> None:  # the rows moved: so do the icons
            bar.set(first, last)
            self._schedule_folder_icons()
        self.tree.configure(yscrollcommand=lambda f, l: scrolled(vsb, f, l),
                            xscrollcommand=lambda f, l: scrolled(hsb, f, l))
        for sequence in ("<Configure>", "<B1-Motion>", "<ButtonRelease-1>"):  # resized, or a column dragged
            self.tree.bind(sequence, self._schedule_folder_icons, add="+")
        self.tree.grid(row=1, column=0, sticky="nsew", padx=(10, 0), pady=(10, 0))
        vsb.grid(row=1, column=1, sticky="ns", padx=(2, 8), pady=10)
        hsb.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 8))

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<space>", lambda e: (self._toggle_selected_rows(), "break")[1])
        self.tree.bind("<Return>", lambda e: self._open_location())
        self.tree.bind("<Right>", lambda e: self._expand_key(True))  # the arrow points right in both languages
        self.tree.bind("<Left>", lambda e: self._expand_key(False))
        for key in ("<Alt-Left>", "<Alt-Right>"):  # a more exact match, so back / forward on the window still run
            self.tree.bind(key, lambda e: None)
        self.tree.bind("<Button-3>", self._on_tree_right_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<<TreeviewSelect>>", self._schedule_folder_icons, add="+")  # a selected row's icon is lighter
        self.legend = ctk.CTkFrame(frame, fg_color="transparent")
        self.about_line = ctk.CTkFrame(self.legend, fg_color="transparent")
        self.about_title = RtlText(self.about_line, font=self._font(12, "bold"), text_color=ACCENT, height=22)
        self.about_desc = RtlText(self.about_line, font=self._font(12), height=22)
        self.about_title.pack(side=self.start_side)
        self.about_steps = ctk.CTkButton(self.about_line, text="", height=24, font=self._font(12),
                                         fg_color="transparent", border_width=1, border_color=BORDER,
                                         hover_color=HOVER, text_color=TEXT, command=self._copy_steps)
        self._about_key = self._about_path = None
        self._legend_levels: set = set()
        self.legend_rows = {}
        for level in (BLOCK, WARN):
            row = ctk.CTkFrame(self.legend, fg_color="transparent")
            color = (TREE_COLORS["Light"][level], TREE_COLORS["Dark"][level])
            for widget in (ctk.CTkLabel(row, text=BLOCK_MARK if level == BLOCK else "⚠", text_color=color,
                                        font=self._font(13), width=18),
                           ctk.CTkLabel(row, text=t(f"legend_{level}"), text_color=color, font=self._font(12))):
                widget.pack(side=self.start_side, padx=(0, 6) if not is_rtl() else (6, 0))
            self.legend_rows[level] = row
        return frame

    def _update_legend(self, levels: set | None = None) -> None:
        if levels is not None:
            self._legend_levels = levels
        shown = [level for level in (BLOCK, WARN) if level in self._legend_levels]
        self.about_line.pack_forget()
        for row in self.legend_rows.values():
            row.pack_forget()
        if self._about_key:
            title = t(f"kf_{self._about_key}_t")
            distro = wsl_disks().get(_known_form(self._about_path)) if self._about_key == "wsl" else None
            self.about_title.set(f"{title}: {distro}" if distro else title)
            self.about_desc.set(t(f"kf_{self._about_key}_d"))
            self.about_steps.pack_forget()
            self.about_desc.pack_forget()
            if self._about_key in ("wsl", "docker") and self._about_path.lower().endswith(".vhdx"):
                self.about_steps.configure(text=t("about_steps"))  # packed before the text, so it always shows
                self.about_steps.pack(side=self.end_side, padx=4)
            self.about_desc.pack(side=self.start_side, padx=10)
            self.about_line.pack(fill="x", padx=12, pady=(0, 4))
        for level in shown:
            self.legend_rows[level].pack(fill="x", padx=12, pady=(0, 2))
        if shown or self._about_key:
            self.legend.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        else:
            self.legend.grid_remove()

    def _update_explain(self) -> None:
        key = self.view.split(":", 1)[1] if self.view.startswith("insight:") else \
              ("dups" if self.view == "dups" else None)
        if key == self._explain_key and (key is None or self.explain.winfo_children()):
            return
        self._explain_key = key
        for widget in self.explain.winfo_children():
            widget.destroy()
        if key is None:
            self.explain.grid_remove()
            return
        if key.startswith("kf_"):
            lines = [(t(f"{key}_t"), t(f"{key}_d"))]
        else:
            since = fmt_day(self.insights.get(key, {}).get("since"))
            lines = [(t(label), t(f"exp_{key}_{n}", date=since)) for n, label in
                     ((1, "exp_what"), (2, "exp_delete"), (3, "exp_tip"))]
        anchor = "e" if is_rtl() else "w"
        for index, (label, text) in enumerate(lines):
            line = ctk.CTkFrame(self.explain, fg_color="transparent")
            line.pack(fill="x", padx=12, pady=(8 if index == 0 else 0, 8 if index == len(lines) - 1 else 2))
            ctk.CTkLabel(line, text=label, font=self._font(12, "bold"), text_color=ACCENT, anchor=anchor,
                         width=95 if not key.startswith("kf_") else 0).pack(side=self.start_side)
            body = RtlText(line, font=self._font(12), height=22)
            body.set(text)
            body.pack(side=self.start_side, padx=8)
        self.explain.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 0))

    def _on_tree_select(self, _event=None) -> None:
        rows = self._selected_rows()
        key = identify(rows[0].path, rows[0].is_dir) if len(rows) == 1 else None
        path = rows[0].path if key else None
        if (key, path) != (self._about_key, self._about_path):
            self._about_key, self._about_path = key, path
            self._update_legend()

    def _copy_steps(self) -> None:
        if self._about_key in ("wsl", "docker") and self._about_path:
            self.clipboard_clear()
            self.clipboard_append(vhd_steps(self._about_path, self._about_key))
            self._set_status("status_steps")

    def _build_bottom_bar(self) -> None:
        s, e = self.start_side, self.end_side
        bar = ctk.CTkFrame(self.body, corner_radius=14, fg_color=SURFACE, border_width=1, border_color=BORDER)
        bar.grid(row=4, column=0, sticky="ew", padx=16, pady=(8, 16))

        buttons = ctk.CTkFrame(bar, fg_color="transparent")
        buttons.pack(side=e, padx=12, pady=10)
        stats = ctk.CTkFrame(bar, fg_color="transparent")
        stats.pack(side=s, padx=12, pady=10)

        def stat_box(title_key: str, color=TEXT, mixed: bool = False):
            if stats.winfo_children():
                ctk.CTkFrame(stats, width=1, height=34, fg_color=BORDER).pack(side=s, padx=4)
            box = ctk.CTkFrame(stats, fg_color="transparent")
            box.pack(side=s, padx=10)
            anchor = "e" if is_rtl() else "w"
            ctk.CTkLabel(box, text=t(title_key), font=self._font(11), text_color=MUTED,
                         anchor=anchor).pack(fill="x")
            if mixed:
                value = RtlText(box, font=self._font(15, "bold"), text_color=color, height=26)
                value.pack(fill="x")
            else:
                value = ctk.CTkLabel(box, text="—", font=self._font(15, "bold"), text_color=color, anchor=anchor)
                value.pack(fill="x")
            return value

        self.lbl_scanned = stat_box("stat_scanned")
        self.lbl_files = stat_box("stat_files")
        files_stat = stats.winfo_children()[-2:]
        self.lbl_selected = stat_box("stat_selected", ACCENT, mixed=True)
        next_stat = stats.winfo_children()[-2]
        self.lbl_freed = stat_box("stat_freed", GOOD)

        def fit(_event=None) -> None:
            shown = files_stat[1].winfo_manager() == "pack"
            room = bar.winfo_width() - buttons.winfo_reqwidth() - 48
            if shown and stats.winfo_reqwidth() > room:
                for widget in files_stat:
                    widget.pack_forget()
            elif not shown and stats.winfo_reqwidth() + sum(w.winfo_reqwidth() + 28 for w in files_stat) <= room:
                divider, box = files_stat
                divider.pack(side=s, padx=4, before=next_stat)
                box.pack(side=s, padx=10, before=next_stat)

        bar.bind("<Configure>", fit, add="+")
        self.trash_btn = ctk.CTkButton(buttons, text=t("btn_trash"), width=180, height=36,
                                       font=self._font(13, "bold"), fg_color=ACCENT_BTN, hover_color=ACCENT_BTN_HOVER,
                                       text_color="#ffffff", command=lambda: self._delete_checked(False))
        self.perm_btn = ctk.CTkButton(buttons, text=t("btn_perm"), width=150, height=36,
                                      font=self._font(13, "bold"), fg_color="transparent", border_width=1,
                                      border_color=DANGER, text_color=DANGER, hover_color=DANGER_SOFT,
                                      text_color_disabled=("gray70", "gray40"),
                                      command=lambda: self._delete_checked(True))
        self.more_btn = ctk.CTkButton(buttons, text=t("btn_more"), width=100, height=36, font=self._font(13),
                                      fg_color="transparent", border_width=1, border_color=BORDER, hover_color=HOVER,
                                      text_color=TEXT, command=self._show_more_menu)
        for c, widget in enumerate(self._ordered([self.trash_btn, self.perm_btn, self.more_btn])):
            widget.grid(row=0, column=c, padx=4)

        # less frequent actions; entry indexes are used by _set_buttons_state
        self.more_menu = tk.Menu(self, tearoff=0, font=(ui_font_family(), 11))
        self.more_menu.add_command(label=t("ctx_open"), command=self._open_location)
        self.more_menu.add_command(label=t("btn_check_all"), command=self._check_all_visible)
        self.more_menu.add_command(label=t("btn_clear"), command=self._uncheck_all)
        self.more_menu.add_command(label=t("btn_smart"), command=self._smart_select)
        self.more_menu.add_separator()
        self.more_menu.add_command(label=t("export"), command=self._export_csv)

    def _show_more_menu(self) -> None:
        btn = self.more_btn
        self.more_menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())

    def _build_context_menu(self) -> None:
        self.context_menu = tk.Menu(self, tearoff=0, font=(ui_font_family(), 11))
        self.context_menu.add_command(label=t("ctx_open"), command=self._open_location)
        self.context_menu.add_command(label=t("ctx_toggle"), command=self._toggle_current)
        self.context_menu.add_command(label=t("ctx_copy"), command=self._copy_path)
        self.context_menu.add_separator()
        self.context_menu.add_command(label=t("ctx_trash"), command=lambda: self._delete_current(False))
        self.context_menu.add_command(label=t("ctx_perm"), command=lambda: self._delete_current(True))

    def _bind_shortcuts(self) -> None:
        def in_table() -> bool:
            return self.focus_get() is self.tree and self.view not in ("summary", "map")

        self.bind("<Delete>", lambda e: self._delete_checked(False) if in_table() else None)
        self.bind("<Shift-Delete>", lambda e: self._delete_checked(True) if in_table() else None)
        self.bind("<Control-a>", lambda e: (self._check_all_visible(), "break")[1] if in_table() else None)
        self.bind("<Control-f>", lambda e: self.search_entry.focus_set() if self.search_entry.winfo_ismapped() else None)
        self.bind("<Alt-Left>", lambda e: self._go_back())
        self.bind("<Alt-Right>", lambda e: self._go_forward())


    def _apply_tree_style(self) -> None:
        colors = TREE_COLORS[ctk.get_appearance_mode()]
        style = ttk.Style(self)
        style.theme_use("clam")
        body_font = self._tree_font = tkfont.Font(family=ui_font_family(), size=11)
        style.layout("Disk.Treeview", [("Disk.Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Disk.Treeview", background=colors["bg"], fieldbackground=colors["bg"],
                        foreground=colors["fg"], rowheight=body_font.metrics("linespace") + 18,
                        font=body_font, borderwidth=0)
        style.map("Disk.Treeview", background=[("selected", colors["sel"])], foreground=[("selected", "#ffffff")])
        style.configure("Disk.Treeview.Heading", background=colors["head"], foreground=colors["head_fg"],
                        font=(ui_font_family(), 10, "bold"), relief="flat", padding=(6, 10), borderwidth=0)
        style.map("Disk.Treeview.Heading", background=[("active", colors["head_active"])])
        for tag in ("odd", "checked", "grp_a", "grp_b"):
            self.tree.tag_configure(tag, background=colors[tag])
        self.tree.tag_configure("even", background=colors["bg"])
        self.tree.tag_configure("block", foreground=colors["block"])
        self.tree.tag_configure("warn", foreground=colors["warn"])
        self.tree.tag_configure("keeper", foreground=colors["keeper"])
        self.tree.tag_configure("other", foreground=colors["muted"])
        self._schedule_folder_icons()  # the icons' background follows the theme

    def _toggle_theme(self) -> None:
        mode = "dark" if self.theme_switch.get() else "light"
        ctk.set_appearance_mode(mode)
        self.settings["theme"] = mode
        save_settings(self.settings)
        self._apply_tree_style()
        self.map_view.schedule_redraw()
        if getattr(self, "_logo_label", None) is not None:
            self._logo_label.configure(bg=self._apply_appearance_mode(SIDEBAR))

    def _on_language(self, value: str) -> None:
        lang = "ar" if value == "العربية" else "en"
        if lang == LANG:
            return
        set_language(lang)
        self.settings["language"] = lang
        save_settings(self.settings)
        self._rebuild_ui()


    def _on_drive_selected(self, label: str) -> None:
        self.path_var.set(self._drives.get(label, label))

    def _browse_folder(self) -> None:
        current = self.path_var.get()
        folder = filedialog.askdirectory(parent=self, initialdir=current if os.path.isdir(current) else "~")
        if folder:
            self.path_var.set(os.path.normpath(folder))

    def _start_scan(self) -> None:
        if self.busy:
            return
        root = os.path.expanduser(self.path_var.get().strip())
        if not root or not os.path.isdir(root):
            dialogs.showerror(t("dlg_invalid_title"), t("dlg_invalid_msg"), parent=self)
            return
        self.scan_root = os.path.abspath(root)
        self.settings["last_path"] = self.scan_root
        save_settings(self.settings)

        self.results = self._empty_results()
        self.tree_root, self.scan_info, self.dup_groups = None, None, None
        self.dup_sizes, self.insights = {}, {}
        self.checked.clear()
        self.expanded.clear()
        self._summary_vars = {}  # nothing carries over: every group starts unticked
        self.scanned_bytes = self.scanned_files = self.skipped = self.freed_bytes = 0
        self._history.clear()
        self._future.clear()
        if self.view.startswith("insight:") or self.view == "dups":
            self.view = "summary"
        self._show_view_widgets()  # also disables back / forward: the history was just cleared
        self.map_view.set_tree(None, None)

        self._set_progress(0.0, "determinate" if is_drive_root(self.scan_root) else "indeterminate")
        self.stop_event = threading.Event()
        self.busy = "scan"
        ScanWorker(self.scan_root, self.msg_q, self.stop_event).start()
        self._set_status("status_scanning", path=self.scan_root)
        self._refresh_all()

    def _stop(self) -> None:
        if self.busy in ("scan", "hash"):
            self.stop_event.set()
            self._set_status("status_stopping")

    def _set_progress(self, value: float, mode: str = "determinate") -> None:
        self._progress = (value, mode)
        self._restore_progress()

    def _restore_progress(self) -> None:
        value, mode = self._progress
        self.progress.stop()
        self.progress.configure(mode=mode)
        if mode == "indeterminate" and self.busy:
            self.progress.start()
        else:
            self.progress.set(value)


    def _poll_queue(self) -> None:
        """Runs on the UI thread: the only place where worker results touch widgets."""
        try:
            for _ in range(200):
                msg = self.msg_q.get_nowait()
                handler = getattr(self, f"_on_msg_{msg[0]}", None)
                if handler:
                    handler(*msg[1:])
        except queue.Empty:
            pass
        except Exception as exc:  # a bad message must never stop the loop
            print(f"UI handler error: {exc!r}", file=sys.stderr)
        self.after(UI_POLL_MS, self._poll_queue)

    def _update_label(self) -> str:
        checking = getattr(self, "_update_thread", None) is not None and self._update_thread.is_alive()
        text = t("upd_checking" if checking else "menu_updates")
        if is_rtl() and _BIDI is None:  # Windows draws it as written: the icon goes last to sit on the right
            return text + "  ↻"
        return "↻  " + text  # Linux's visual() puts what comes first on the right in Arabic

    def _check_updates(self) -> None:
        # the app's only connection to the internet, and only when the user asks for it
        if getattr(self, "_update_thread", None) and self._update_thread.is_alive() or self.busy == "update":
            return
        if self._updated_to:  # already installed: only the restart is left
            self._offer_restart()
            return

        def work() -> None:
            try:
                self.msg_q.put(("update_result", fetch_latest_release(), None))
            except Exception as exc:
                self.msg_q.put(("update_result", None, exc))
        self.configure(cursor="watch")
        self._update_thread = threading.Thread(target=work, daemon=True)
        self._update_thread.start()
        self.update_btn.configure(text=self._update_label(), state="disabled")

    def _on_msg_update_result(self, release: tuple | None, error: Exception | None) -> None:
        self._update_thread.join(1)
        self.configure(cursor="")
        self.update_btn.configure(text=self._update_label(), state="normal")
        if error is not None or release is None:
            dialogs.showinfo(t("upd_title"), t("upd_failed"), parent=self)
            return
        tag, asset = release
        new = tag.lstrip("vV")
        if version_tuple(tag) <= version_tuple(APP_VERSION):
            dialogs.showinfo(t("upd_title"), t("upd_latest", current=APP_VERSION), parent=self)
        elif self_update_dir() and asset:  # the Windows app installs it itself
            if dialogs.askyesno(t("upd_title"), t("upd_new_auto", new=new, current=APP_VERSION,
                                                  size=human_size(asset["size"])), parent=self):
                self._start_update(new, asset, self_update_dir())
        elif dialogs.askyesno(t("upd_title"), t("upd_new", new=new, current=APP_VERSION), parent=self):
            webbrowser.open(RELEASES_PAGE)  # from the source code, or no file that can be checked

    def _start_update(self, new: str, asset: dict, folder: str) -> None:
        if self.busy:
            self._set_status("status_busy")
            return
        self.busy = "update"
        with UPDATE_LOCK:  # waits for a clean-up that is under way, and stops any later one
            self._update_started = True
        self._update_cancel = threading.Event()
        self._set_buttons_state()
        self.update_btn.configure(state="disabled")
        self._set_progress(0.0)
        self._set_status("upd_downloading", pct="0")

        def work() -> None:
            zip_path = os.path.join(folder, UPDATE_DIR, "update.zip")
            try:
                try:
                    os.makedirs(os.path.join(folder, UPDATE_DIR), exist_ok=True)
                except OSError:
                    raise UpdateError("upd_err_write") from None
                if shutil.disk_usage(folder).free < 5 * asset["size"]:  # the download and its unpacked files
                    raise UpdateError("upd_err_space")
                shown = [-1]

                def progress(fraction: float) -> None:
                    pct = int(fraction * 100)
                    if pct != shown[0]:
                        shown[0] = pct
                        self.msg_q.put(("update_progress", fraction))
                try:
                    download_update(asset, zip_path, progress, self._update_cancel)
                except OSError:
                    raise UpdateError("upd_err_net") from None
                if self._update_cancel.is_set():
                    raise UpdateError("upd_err_net")
                self.msg_q.put(("update_progress", None))
                apply_update(zip_path, folder, _running_exe_name())
                self.msg_q.put(("update_done", new, None))
            except UpdateError as exc:
                self.msg_q.put(("update_done", new, exc.key))
            except Exception:
                self.msg_q.put(("update_done", new, "upd_err_files"))
            finally:
                try:
                    os.remove(zip_path)
                except OSError:
                    pass
        self._update_job = threading.Thread(target=work, daemon=True)
        self._update_job.start()

    def _on_msg_update_progress(self, fraction: float | None) -> None:
        if fraction is None:
            self._set_progress(1.0)
            self._set_status("upd_installing")
        else:
            self._set_progress(fraction)
            self._set_status("upd_downloading", pct=str(int(fraction * 100)))

    def _on_msg_update_done(self, new: str, error: str | None) -> None:
        self._update_job.join(5)
        self.busy = None
        self._set_buttons_state()
        self.update_btn.configure(state="normal")
        if error:
            self._set_progress(0.0)
            self._set_status("status_upd_failed")
            if not self._update_cancel.is_set() and dialogs.askyesno(
                    t("upd_title"), t("upd_not_done", reason=t(error)), parent=self):
                webbrowser.open(RELEASES_PAGE)
            return
        self._updated_to = new
        self._set_progress(1.0)
        self._set_status("status_upd_done", new=new)
        self._offer_restart()

    def _offer_restart(self) -> None:
        if self._ask_restart(self._updated_to):
            self._restart()

    def _ask_restart(self, new: str) -> bool:
        """«The update completed successfully», with Restart the app / Later. True for Restart."""
        win = ctk.CTkToplevel(self)
        win.title(t("upd_title"))
        win.resizable(False, False)
        win.transient(self)
        if IS_WIN:
            win.after(250, lambda: win.iconbitmap(resource_path("icon.ico")))  # CTk sets its own icon first
        answer = [False]

        def close(value: bool) -> None:
            answer[0] = value
            win.grab_release()
            win.destroy()

        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(padx=28, pady=(24, 20))
        ctk.CTkLabel(body, text=t("upd_done"), font=self._font(16, "bold"), text_color=TEXT).pack()
        ctk.CTkLabel(body, text=rtl(t("upd_done_hint", new=new)), font=self._font(13), text_color=MUTED).pack(pady=(6, 18))
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.pack()
        restart = ctk.CTkButton(buttons, text=t("upd_restart"), height=34, font=self._font(13, "bold"),
                                fg_color=ACCENT_BTN, hover_color=ACCENT_BTN_HOVER, text_color="#ffffff",
                                command=lambda: close(True))
        restart.pack(side=self.start_side, padx=6)
        ctk.CTkButton(buttons, text=t("upd_later"), height=34, width=100, font=self._font(13),
                      fg_color="transparent", border_width=1, border_color=BORDER, hover_color=HOVER,
                      text_color=TEXT, command=lambda: close(False)).pack(side=self.start_side, padx=6)
        win.protocol("WM_DELETE_WINDOW", lambda: close(False))
        win.bind("<Escape>", lambda e: close(False))
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        try:
            win.wait_visibility()
            win.grab_set()
        except tk.TclError:
            pass
        restart.focus_set()
        self.wait_window(win)
        return answer[0]

    def _restart(self) -> None:
        """Start the app again (now the new version, at the same place) and close this one."""
        exe = sys.executable
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            # PYINSTALLER_RESET_ENVIRONMENT: the new process is a fresh app, not a child of this one
            subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True, creationflags=flags,
                             env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
        except OSError:
            dialogs.showinfo(t("upd_title"), t("status_upd_done", new=self._updated_to), parent=self)
            return
        self._on_close()

    def _clean_old_version(self) -> None:
        """The previous version's renamed files go once this one has started; a file still in use (the old
        app was just closing) is tried again a little later, then at the next start."""
        folder = self_update_dir()

        def work() -> None:
            for _ in range(10):
                with UPDATE_LOCK:
                    if self._update_started:
                        return  # a new update is using the folder now: leave it alone
                    if not finish_update(folder):
                        return
                time.sleep(3)
        threading.Thread(target=work, daemon=True).start()

    def _on_msg_progress(self, files, dirs, total, errors, current, fraction, elapsed) -> None:
        self.scanned_files, self.scanned_bytes, self.skipped = files, total, errors
        if fraction is not None:
            self._progress = (fraction, "determinate")
            self.progress.set(fraction)
        speed = files / elapsed if elapsed > 0 else 0
        self._set_status("status_progress", pct=f"{fraction * 100:.0f}%  •  " if fraction is not None else "",
                         files=f"{files:,}", dirs=f"{dirs:,}", speed=f"{speed:,.0f}", errors=f"{errors:,}",
                         path=shorten_middle(current, 80))
        self._update_summary()

    def _on_msg_snapshot(self, results: dict) -> None:
        self.results = results
        if self.view in ("files", "folders"):
            self._refresh_table_keep_view()

    def _on_msg_done(self, info: dict) -> None:
        self.busy = None
        self._set_progress(1.0)
        info["time"] = time.time()
        self.scan_info = info
        self.scanned_files, self.scanned_bytes, self.skipped = info["files"], info["bytes"], info["errors"]
        self.results = info["results"]
        self.tree_root = info["tree"]
        self.dup_sizes = info["dup_sizes"]

        previous = load_history(self.scan_root)
        if not info["stopped"]:
            save_history(self.scan_root, info["big_folders"])
        self._build_insights(info, previous)
        self._save_scan_cache()
        self.map_view.set_tree(self.tree_root, self.scan_root)

        key = "status_stopped" if info["stopped"] else "status_done"
        self._set_status(key, secs=f"{info['elapsed']:.1f}", files=f"{info['files']:,}",
                         dirs=f"{info['dirs']:,}", errors=f"{info['errors']:,}")
        self._refresh_all()
        if self.view == "dups" and self.dup_groups is None and not info["stopped"]:
            self._start_dups()  # the Duplicates page was opened while the scan was running

    def _on_msg_scan_error(self, text: str) -> None:
        self.busy = None
        self._set_progress(0.0)
        self._set_status("status_error", msg=text)
        self._refresh_all()
        dialogs.showerror(t("dlg_scan_error_title"), text, parent=self)

    def _on_msg_dup_progress(self, done, total, stage) -> None:
        self._set_progress(done / total if total else 0)
        self._set_status("status_hashing", i=f"{done:,}", n=f"{total:,}", stage=t(stage))

    def _on_msg_dup_done(self, groups, stopped) -> None:
        self.busy = None
        self._set_progress(1.0)
        self.dup_groups = None if stopped else groups  # partial results: the search can be started again
        wasted = sum(size * (len(files) - 1) for size, files in groups)
        if stopped:
            self._set_status("status_dups_stopped")
        elif groups:
            self._set_status("status_dups_done", groups=f"{len(groups):,}", size=human_size(wasted))
        else:
            self._set_status("status_dups_none", min=human_size(DUP_MIN))
        if not stopped:
            self._save_scan_cache()
        self._render_insights()
        self._refresh_view()
        self._set_buttons_state()

    def _on_msg_delete_progress(self, index, total, path) -> None:
        self._set_progress(index / total)
        self._set_status("status_deleting", i=index, n=total, path=shorten_middle(path, 80))

    def _on_msg_delete_done(self, entries, failed, permanent) -> None:
        self.busy = None
        freed = sum(entry[1] for entry in entries)
        self._apply_deletions(entries)
        self._save_scan_cache()
        self.freed_bytes += freed
        failed_paths = {path for path, _ in failed}
        self._set_status("status_deleted" if permanent else "status_trashed", method=t("method_perm"),
                         n=sum(1 for entry in entries if entry[0] not in failed_paths), size=human_size(freed),
                         failed=t("status_failed", n=len(failed)) if failed else "")
        self._refresh_all()
        if failed:
            lines = "\n".join(f"• {shorten_middle(p, 70)}\n   {err}" for p, err in failed[:10])
            more = t("dlg_more", n=len(failed) - 10) if len(failed) > 10 else ""
            dialogs.showwarning(t("dlg_failed_title"),
                                t("dlg_failed_msg", ok=len(entries), n=len(failed), lines=lines, more=more),
                                parent=self)


    def _save_scan_cache(self) -> None:
        if not self.scan_root or not self.scan_info or self.scan_info.get("stopped"):
            return
        data = {
            "root": _norm(self.scan_root), "time": self.scan_info.get("time") or time.time(), "version": APP_VERSION,
            "stats": [self.scanned_files, self.scanned_bytes, self.skipped],
            "results": self.results, "tree": self.tree_root,
            "insights": {k: {**ins, "rows": [list(r) for r in ins["rows"]]} for k, ins in self.insights.items()},
            "dup_sizes": [[size, paths] for size, paths in self.dup_sizes.items()],
            "dup_groups": self.dup_groups,
        }
        text = json.dumps(data, ensure_ascii=False)  # serialised here: the lists keep changing afterwards
        threading.Thread(target=_write_json, args=(SCAN_CACHE, text), daemon=True).start()

    def _load_scan_cache(self) -> None:
        root = os.path.abspath(os.path.expanduser(self.path_var.get().strip() or "."))
        data = _read_json(SCAN_CACHE)
        # another version may sort, size or warn about things differently: its results wait for a new scan
        if data.get("root") != _norm(root) or data.get("version") != APP_VERSION:
            return
        try:
            results = self._empty_results()
            results.update({k: [tuple(it) for it in v] for k, v in data["results"].items()})
            insights = {k: {**ins, "rows": [Row(*r) for r in ins["rows"]]} for k, ins in data["insights"].items()}
            dup_sizes = {int(size): list(paths) for size, paths in data["dup_sizes"]}
            groups = data.get("dup_groups")
            dup_groups = None if groups is None else [(int(s), [tuple(f) for f in files]) for s, files in groups]
            files, total, skipped = (int(x) for x in data["stats"])
            stamp = float(data["time"])
            tree = data.get("tree") if _valid_tree(data.get("tree")) else None

            # the file may be damaged or edited: keep only entries inside the root that still fit their group
            prefix = os.path.join(_norm(root), "")

            def inside(path) -> bool:
                return isinstance(path, str) and _norm(path).startswith(prefix)

            cfa = _cfa_enabled()

            def fits(key: str, row: Row) -> bool:
                ext = file_extension(row.path)
                if key in ("cache", "dev", "dumps") and cfa_blocks(row.path, cfa):
                    return False
                rule = {"cache": lambda: row.is_dir is True and is_cache_dir(row.path),
                        "dev": lambda: row.is_dir is True and junk_kind(row.path, os.path.basename(row.path)) == "dev",
                        "installers": lambda: row.is_dir is False and ext in INSTALLER_EXTS and
                        os.path.join(os.path.normcase(os.path.dirname(row.path)), "") == DOWNLOADS_PREFIX,
                        "dumps": lambda: row.is_dir is False and (ext in DUMP_EXTS or ext in LOG_EXTS)
                        and _diagnostic_place(row.path)}.get(key)
                return (inside(row.path) and isinstance(row.size, int) and check_path_safety(row.path)[0] != BLOCK
                        and (rule is None or rule()))

            results = {k: [it for it in v if inside(it[1])] for k, v in results.items()}
            for key, ins in insights.items():
                ins["rows"] = [r for r in ins["rows"] if fits(key, r)]
            dup_sizes = {s: [p for p in ps if inside(p) and not _dup_excluded(p)] for s, ps in dup_sizes.items()}
            if dup_groups is not None:
                dup_groups = [(s, kept) for s, files in dup_groups
                              if len(kept := [f for f in files if inside(f[0]) and not _dup_excluded(f[0])]) > 1]
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            return
        self.scan_root, self.scan_info = root, {"cached": stamp, "time": stamp}
        self._summary_vars = {}
        self.expanded.clear()
        self.results, self.insights, self.tree_root = results, insights, tree
        self.dup_sizes, self.dup_groups = dup_sizes, dup_groups
        self.scanned_files, self.scanned_bytes, self.skipped = files, total, skipped
        self.map_view.set_tree(self.tree_root, self.scan_root)
        self._set_status("status_cached", date=fmt_date(stamp))
        self._refresh_all()

        sizes: dict[str, int] = {}
        for items in results.values():
            sizes.update((it[1], it[0]) for it in items)
        for ins in insights.values():
            sizes.update((r.path, r.size) for r in ins["rows"])
        for size, group in dup_groups or []:
            sizes.update((f[0], size) for f in group)

        def find_missing(q: queue.Queue = self.msg_q) -> None:
            q.put(("cache_missing", [(p, s) for p, s in sizes.items() if not os.path.lexists(p)]))
        threading.Thread(target=find_missing, daemon=True).start()

    def _on_msg_cache_missing(self, gone: list) -> None:
        if not gone or not self.scan_info or "cached" not in self.scan_info:
            return
        if self.busy:
            self.after(1000, lambda: self._on_msg_cache_missing(gone))
            return
        entries, seen = [], set()
        for path, size in sorted(gone, key=lambda g: len(g[0])):
            parent = os.path.dirname(path)
            while parent not in seen and os.path.dirname(parent) != parent:
                parent = os.path.dirname(parent)
            if parent not in seen:
                seen.add(path)
                entries.append((path, size, False, True))
        self._apply_deletions(entries)
        self._save_scan_cache()
        self._render_insights()
        self._refresh_view()
        self._update_summary()

    def _build_insights(self, info: dict, previous: dict | None) -> None:
        sep = os.sep

        def allowed(path: str, allow_warn: bool = True) -> bool:
            level = check_path_safety(path)[0]
            return level == SAFE or (allow_warn and level == WARN)

        cfa = _cfa_enabled()

        def unguarded(items) -> list:
            """Leftovers in folders Windows guards from this app: deleting them would only bring its notice."""
            return [it for it in items if not cfa_blocks(it[1], cfa)]

        def folder_rows(items, allow_warn: bool = True) -> list[Row]:
            items = sorted(items, key=lambda it: it[0], reverse=True)
            return [Row(s, p, True, f"{n:,}", newest) for s, p, n, newest in items if allowed(p, allow_warn)]

        def file_rows(items, allow_warn: bool = True) -> list[Row]:
            return [Row(s, p, False, None, m) for s, p, m in sorted(items, reverse=True)
                    if s > 0 and allowed(p, allow_warn)]

        def outermost(items) -> list:
            kept: list = []
            for item in sorted(items, key=lambda it: len(it[1])):
                if not any(item[1].startswith(k[1] + sep) for k in kept):
                    kept.append(item)
            return kept

        ins: dict[str, dict] = {
            "cache": {"rows": folder_rows(unguarded(info["junk"]["cache"])), "info_col": "col_files"},
            "dev": {"rows": folder_rows(unguarded(info["junk"]["dev"])), "info_col": "col_files"},
            "installers": {"rows": file_rows(info["installers"]), "info_col": "col_type"},
            "stale": {"rows": folder_rows(outermost(info["stale"]), allow_warn=False), "info_col": "col_files"},
            "old": {"rows": file_rows(info["old_files"], allow_warn=False), "info_col": "col_type"},
            "dumps": {"rows": file_rows(unguarded(info["dumps"])), "info_col": "col_type"},
        }

        if previous and not info["stopped"]:
            old, new = previous["folders"], info["big_folders"]
            deltas = {}
            for path, size in new.items():
                if path in old:
                    if size - old[path] >= GROWTH_MIN:
                        deltas[path] = size - old[path]
                elif os.path.dirname(path) in old and size - HISTORY_MIN >= GROWTH_MIN:
                    deltas[path] = size - HISTORY_MIN  # it was below HISTORY_MIN, so it grew at least this much
            deltas.pop(self.scan_root, None)
            candidates = sorted(deltas, key=deltas.get, reverse=True)[:300]
            rows, growth_total = [], 0
            for path in candidates:
                delta = deltas[path]
                if any(q.startswith(path + sep) and deltas[q] >= 0.9 * delta for q in candidates):
                    continue
                if allowed(path):
                    rows.append(Row(new[path], path, True, "+" + human_size(delta), None))
            kept = [r.path for r in rows]
            for path in kept:
                if not any(path.startswith(q + sep) for q in kept):
                    growth_total += deltas[path]
            ins["growth"] = {"rows": rows, "info_col": "col_change", "since": previous.get("time"),
                             "delta": growth_total, "deltas": {r.path: deltas[r.path] for r in rows}}

        candidates = [(s, p, True, newest) for s, p, _n, newest in info["results"]["folders"]]
        candidates += [(s, p, False, m) for s, p, m in info["results"]["all"]]
        known: dict[str, list[Row]] = {}
        for size, path, is_dir, mtime in sorted(candidates, key=lambda c: len(c[1])):
            key = identify(path, is_dir)
            if not key or not allowed(path):
                continue
            rows = known.setdefault(key, [])
            if not any(path.startswith(r.path + sep) for r in rows):
                rows.append(Row(size, path, is_dir, None, mtime))
        for key, rows in known.items():
            ins[f"kf_{key}"] = {"rows": sorted(rows, key=lambda r: r.size, reverse=True), "info_col": "col_type"}
        self.insights = ins

    def _render_insights(self) -> None:
        panel = self.nav_insights
        for widget in panel.winfo_children():
            widget.destroy()
        self._insight_rows: dict[str, dict] = {}
        if self.scan_info is None:
            text = t("insights_wait") if self.busy == "scan" else t("insights_empty")
            ctk.CTkLabel(panel, text=wrap_for_display(text, 34), font=self._font(12),
                         wraplength=0 if _BIDI is not None else SIDEBAR_WIDTH - 50,
                         justify="right" if is_rtl() else "left", text_color=MUTED).pack(pady=8, padx=14,
                                                                                         anchor="e" if is_rtl() else "w")
            return
        for key in INSIGHT_ORDER:
            if key == "dups":
                if self.dup_groups is None:
                    size_text = ""
                else:
                    size_text = human_size(sum(size * (len(files) - 1) for size, files in self.dup_groups))
                view = "dups"
            else:
                ins = self.insights.get(key)
                if not ins or not ins["rows"]:
                    continue
                if key == "growth":
                    size_text = "+" + human_size(ins.get("delta", 0))
                else:
                    size_text = human_size(sum(r.size for r in ins["rows"]))
                view = f"insight:{key}"
            item = self._nav_item(panel, t(f"ins_{key}_t"), size_text, lambda v=view: self._set_view(v), padx=4)
            self._style_nav_item(item, self.view == view)
            self._insight_rows[view] = item

    def _summary_entries(self, key: str) -> list[tuple]:
        if key == "dups":
            entries = []
            for size, files in self.dup_groups or []:
                keeper = self._dup_keeper(files)
                entries += [(f[0], size, False) for f in files
                            if f[0] != keeper and check_path_safety(f[0])[0] != BLOCK]
            return entries
        return [(r.path, r.size, r.is_dir) for r in self.insights.get(key, {}).get("rows", [])]

    def _summary_selection(self, keys=None) -> list[tuple]:
        """What cleaning the ticked groups (or `keys`) would remove: each path once, last copies kept."""
        if keys is None:
            keys = [key for key, var in self._summary_vars.items() if var.get()]
        chosen = [e for key in keys for e in self._summary_entries(key)]
        kept: list[tuple] = []
        seen: set[str] = set()
        for entry in sorted(chosen, key=lambda e: len(e[0])):
            path, parent = entry[0], os.path.dirname(entry[0])
            while path not in seen and parent != path:
                path, parent = parent, os.path.dirname(parent)
            if path not in seen:
                kept.append(entry)
                seen.add(entry[0])
        spared = set(self._protect_last_copies([e[0] for e in kept]))
        return [e for e in kept if e[0] not in spared]

    def _render_summary(self) -> None:
        panel = self.summary_view
        for widget in panel.winfo_children():
            widget.destroy()
        anchor, justify = ("e", "right") if is_rtl() else ("w", "left")
        muted = ("gray35", "gray65")
        if self.scan_info is None:
            text = t("sum_scanning") if self.busy == "scan" else t("sum_welcome")
            ctk.CTkLabel(panel, text=text, font=self._font(16), text_color=muted).pack(pady=80)
            return

        sizes = {key: sum(e[1] for e in self._summary_entries(key)) for key in SAFE_KEYS}
        for key in SAFE_KEYS:
            if key not in self._summary_vars:
                self._summary_vars[key] = tk.BooleanVar(value=key in SAFE_DEFAULTS)
        total = sum(e[1] for e in self._summary_selection(SAFE_KEYS))

        head = RtlText(panel, font=self._font(26, "bold"), text_color=TEXT, height=46)
        head.set(t("sum_headline", size=human_size(total)) if total else t("sum_nothing"))
        head.pack(fill="x", padx=18, pady=(18, 6))
        self._drive_bar(panel, total)
        # the headline stays short: the large type does not wrap, so the explanation goes in smaller lines below
        lines = ["sum_sub", "sum_sub2"] if total else ["sum_nothing_sub"]
        for n, key in enumerate(lines):
            sub = RtlText(panel, font=self._font(13), text_color=muted, height=22)
            sub.set(t(key))
            sub.pack(fill="x", padx=18, pady=(0, 10) if n == len(lines) - 1 else 0)

        def section(title_key: str) -> None:
            ctk.CTkLabel(panel, text=t(title_key), font=self._font(15, "bold"), text_color=TEXT,
                         anchor=anchor).pack(fill="x", padx=18, pady=(16, 4))

        has_dup_candidates = any(len(paths) > 1 for paths in self.dup_sizes.values())
        safe_rows = [k for k in SAFE_KEYS if sizes[k] > 0 or (k == "dups" and self.dup_groups is None
                                                               and has_dup_candidates and not self.busy)]
        if safe_rows:
            section("sum_safe")
        for key in safe_rows:
            desc = {"dev": "sum_dev_d", "dups": "sum_dups_d"}.get(key, f"ins_{key}_d")
            if key == "dups" and self.dup_groups is None:
                self._summary_row(t("ins_dups_t"), t(desc), "", action=(t("sum_find_dups"), self._start_dups))
            else:
                self._summary_row(t(f"ins_{key}_t"), t(desc), human_size(sizes[key]), var=self._summary_vars[key],
                                  action=(t("sum_show"), lambda k=key: self._set_view(
                                      "dups" if k == "dups" else f"insight:{k}")))
        if total:
            self.clean_btn = ctk.CTkButton(panel, height=44, corner_radius=10, font=self._font(15, "bold"),
                                           command=self._clean_summary, fg_color=ACCENT_BTN,
                                           hover_color=ACCENT_BTN_HOVER, text_color="#ffffff")
            self.clean_btn.pack(anchor=anchor, padx=16, pady=(12, 4))
            self._update_clean_button()

        review = [k for k in ("growth", "stale", "old") if self.insights.get(k, {}).get("rows")]
        known = [k for k, ins in self.insights.items() if k.startswith("kf_")
                 and sum(r.size for r in ins["rows"]) >= KNOWN_MIN]
        known.sort(key=lambda k: sum(r.size for r in self.insights[k]["rows"]), reverse=True)
        if review or known:
            section("sum_review")
            sub = RtlText(panel, font=self._font(12), text_color=muted, height=20)
            sub.set(t("sum_review_sub"))
            sub.pack(fill="x", padx=18, pady=(0, 6))
        for key in review + known:
            ins = self.insights[key]
            size = ins.get("delta", 0) if key == "growth" else sum(r.size for r in ins["rows"])
            title, desc = (t(f"{key}_t"), t(f"{key}_d")) if key.startswith("kf_") else \
                          (t(f"ins_{key}_t"), t(f"ins_{key}_d", date=fmt_day(ins.get("since"))))
            self._summary_row(title, desc, ("+" if key == "growth" else "") + human_size(size),
                              action=(t("sum_show"), lambda k=key: self._set_view(f"insight:{k}")))

    def _drive_usage(self):
        try:
            usage = shutil.disk_usage(self.scan_root)
        except (OSError, TypeError, ValueError):
            return None
        return usage if usage.total > 0 else None

    def _drive_bar(self, panel, can_free: int) -> None:
        usage = self._drive_usage()
        if usage is None:
            return
        total, used, free = usage.total, usage.used, usage.free
        can_free = max(0, min(can_free, used))
        box = ctk.CTkFrame(panel, fg_color="transparent")
        box.pack(fill="x", padx=18, pady=(2, 8))
        track = ctk.CTkFrame(box, height=12, corner_radius=6, fg_color=BORDER)
        track.pack(fill="x")

        def put(start: float, width: float, color, radius: int) -> None:
            if width < 0.003:
                return
            relx = 1 - start - width if is_rtl() else start
            ctk.CTkFrame(track, height=12, corner_radius=radius, fg_color=color).place(
                relx=relx, rely=0, relwidth=width, relheight=1)

        put(0, used / total, ACCENT_BTN, 6)
        put((used - can_free) / total, can_free / total, BAR_FREEABLE, 0)

        legend = ctk.CTkFrame(box, fg_color="transparent")
        legend.pack(fill="x", pady=(8, 0))
        items = [(ACCENT_BTN, t("bar_used", size=human_size(used)))]
        if can_free:
            items.append((BAR_FREEABLE, t("bar_clean", size=human_size(can_free))))
        items.append((BORDER, t("bar_free", size=human_size(free))))
        for color, text in items:
            ctk.CTkFrame(legend, width=10, height=10, corner_radius=5, fg_color=color).pack(side=self.start_side)
            label = RtlText(legend, font=self._font(12), text_color=MUTED, height=20)
            label.set(text)
            label.pack(side=self.start_side, padx=(6, 18) if not is_rtl() else (18, 6))
        unseen = (self.scan_info or {}).get("unseen", 0)
        if unseen >= UNSEEN_MIN:
            note = RtlText(box, font=self._font(12), text_color=MUTED, height=20)
            note.set(t("bar_unseen" if IS_WIN else "bar_unseen_linux", size=human_size(unseen)))
            note.pack(fill="x", pady=(6, 0))
            holder = self._locked_lines(box, (self.scan_info or {}).get("denied", []))
            if IS_WIN:  # Settings → System → Storage shows restore points, hibernation and the rest, no admin needed
                ctk.CTkButton(holder, text=t("bar_unseen_link"), height=22, width=0, border_spacing=0, corner_radius=0,
                              font=self._font(12), fg_color="transparent", hover_color=HOVER, text_color=ACCENT,
                              command=open_storage_settings).pack(anchor="e" if is_rtl() else "w")

    def _locked_lines(self, box, denied: list):
        """Where the unseen space probably is: a card naming the known folders the scan was not allowed to open,
        those the user can shrink first, then, after a gap, those to leave, each with what it is and what to do.
        Gives the frame the storage link goes in."""
        places, others = locked_places(denied)
        anchor = "e" if is_rtl() else "w"
        holder = box
        if places:
            card = ctk.CTkFrame(box, corner_radius=10, fg_color=SURFACE_2)
            card.pack(fill="x", pady=(8, 0))
            holder = ctk.CTkFrame(card, fg_color="transparent")
            holder.pack(fill="x", padx=14, pady=(10, 8))
            head = RtlText(holder, font=self._font(13, "bold"), text_color=TEXT, height=22)
            head.set(t("locked_head"))
            head.pack(anchor=anchor, pady=(0, 4))
            rows = ctk.CTkFrame(holder, fg_color="transparent")  # one grid: the texts line up in both groups
            rows.pack(fill="x")
            title_col, desc_col = (1, 0) if is_rtl() else (0, 1)
            rows.grid_columnconfigure(desc_col, weight=1)
            row = 0
            for group in ([k for k in places if k in LOCKED_SHRINK], [k for k in places if k not in LOCKED_SHRINK]):
                for index, key in enumerate(group):
                    gap = (10, 0) if index == 0 and row else (0, 0)  # a little space before what to leave
                    title = RtlText(rows, font=self._font(12, "bold"), text_color=TEXT, height=22)
                    title.set(t(f"locked_{key}_t"))
                    title.grid(row=row, column=title_col, sticky=anchor, pady=gap)
                    desc = RtlText(rows, font=self._font(12), text_color=MUTED, height=22)
                    desc.set(t(f"locked_{key}_d"))
                    desc.grid(row=row, column=desc_col, sticky=anchor, padx=(14, 0) if not is_rtl() else (0, 14),
                              pady=gap)
                    row += 1
        if others:
            more = RtlText(holder, font=self._font(12), text_color=MUTED, height=20)
            more.set(t("locked_more" if places else "locked_count", n=f"{others:,}"))
            more.pack(anchor=anchor, pady=(6, 0) if places else 0)
        return holder

    def _summary_row(self, title: str, desc: str, size_text: str, var=None, action=None) -> None:
        row = ctk.CTkFrame(self.summary_view, corner_radius=12, fg_color=SURFACE_2)
        row.pack(fill="x", padx=14, pady=4)
        cells = []
        if var is not None:
            cells.append(ctk.CTkCheckBox(row, text="", variable=var, width=24, checkbox_width=22,
                                         checkbox_height=22, corner_radius=6, border_width=2,
                                         fg_color=ACCENT_BTN, hover_color=ACCENT_BTN_HOVER,
                                         command=self._update_clean_button))
        text_box = ctk.CTkFrame(row, fg_color="transparent")
        title_line = RtlText(text_box, font=self._font(14, "bold"), text_color=TEXT, height=24)
        title_line.set(title)
        title_line.pack(fill="x")
        desc_line = RtlText(text_box, font=self._font(12), text_color=MUTED, height=20)
        desc_line.set(desc)
        desc_line.pack(fill="x")
        cells.append(text_box)
        cells.append(ctk.CTkLabel(row, text=size_text, font=self._font(16, "bold"), text_color=TEXT, width=110))
        if action:
            cells.append(ctk.CTkButton(row, text=action[0], width=90 if var is not None or size_text else 150,
                                       height=30, font=self._font(12), fg_color="transparent", border_width=1,
                                       border_color=BORDER, hover_color=HOVER, text_color=TEXT,
                                       command=action[1]))
        if var is None:
            cells.insert(0, ctk.CTkFrame(row, width=24, height=1, fg_color="transparent"))
        cells = self._ordered(cells)
        for column, cell in enumerate(cells):
            cell.grid(row=0, column=column, padx=10, pady=8, sticky="ew" if cell is text_box else "")
        row.grid_columnconfigure(cells.index(text_box), weight=1)

    def _update_clean_button(self) -> None:
        if not getattr(self, "clean_btn", None) or not self.clean_btn.winfo_exists():
            return
        chosen = self._summary_selection()
        self.clean_btn.configure(text=t("sum_clean", size=human_size(sum(e[1] for e in chosen))),
                                 state="normal" if chosen and not self.busy else "disabled")

    def _clean_summary(self) -> None:
        chosen = self._summary_selection()
        if chosen:
            self._delete_checked(False, only=chosen)

    def _start_dups(self) -> None:
        if self.scan_info is None:
            return
        if self.busy:
            self._set_status("status_busy")
            return
        candidates = {s: ps for s, ps in self.dup_sizes.items() if len(ps) > 1}
        if not candidates:
            self.dup_groups = []
            self._set_status("status_dups_none", min=human_size(DUP_MIN))
            self._render_insights()
            return
        self.busy = "hash"
        self.stop_event = threading.Event()
        self._set_progress(0.0)
        threading.Thread(target=duplicate_worker, args=(candidates, self.msg_q, self.stop_event),
                         daemon=True).start()
        self._set_status("status_hashing", i="0", n=f"{sum(len(p) for p in candidates.values()):,}",
                         stage=t("stage_quick"))
        self._set_buttons_state()
        if self.view == "summary":
            self._render_summary()

    @staticmethod
    def _dup_keeper(files: list) -> str:
        """The 'original': a copy outside Downloads (a second download is the usual extra copy), then the one
        created first, then the shortest path."""
        return min(files, key=lambda f: (check_path_safety(f[0])[0] == BLOCK,  # a copy that can't be deleted is
                                         os.path.normcase(f[0]).startswith(DOWNLOADS_PREFIX),  # never the one kept
                                         f[2], len(f[0])))[0]

    def _smart_select(self) -> None:
        count = 0
        for size, files in self.dup_groups or []:
            keeper = self._dup_keeper(files)
            for path, _, _ in files:
                if path != keeper and check_path_safety(path)[0] != BLOCK:
                    self.checked[path] = [size, False]
                    count += 1
        self._set_status("status_smart", n=count)
        self._after_check_change()


    def _set_view(self, view: str, remember: bool = True) -> None:
        if remember and view != self.view:
            self._history.append(self.view)
            self._future.clear()
        if view != self.view and self._search_text:  # a search belongs to the page it was typed on
            self._search_text = ""
            self.search_entry.delete(0, "end")
        self.view = view
        self.sort_col, self.sort_reverse = "size", True
        self._show_view_widgets()
        if view == "dups" and self.dup_groups is None:
            self._start_dups()
        self._render_insights()
        self._refresh_view()
        self._set_buttons_state()

    def _go_back(self) -> None:
        if self._history:
            self._future.append(self.view)
            self._set_view(self._history.pop(), remember=False)

    def _go_forward(self) -> None:
        if self._future:
            self._history.append(self.view)
            self._set_view(self._future.pop(), remember=False)

    def _show_view_widgets(self) -> None:
        panes = {"map": self.map_view, "summary": self.summary_view}
        shown = panes.get(self.view, self.table_frame)
        for pane in (self.map_view, self.summary_view, self.table_frame):
            if pane is not shown:
                pane.grid_remove()
        shown.grid()
        if self.view == "map":
            self.map_view.schedule_redraw()
        for key, item in self._nav_rows.items():
            self._style_nav_item(item, key == self.view)
        for key, item in getattr(self, "_insight_rows", {}).items():
            if item["row"].winfo_exists():
                self._style_nav_item(item, key == self.view)
        self.page_title.set(self._page_title())
        self._update_explain()
        self.back_btn.configure(state="normal" if self._history else "disabled")
        self.forward_btn.configure(state="normal" if self._future else "disabled")
        table = self.view not in ("summary", "map")
        for widget, shown in ((self.filter_seg, self.view == "files"), (self.search_entry, table),
                              (self.select_all_btn, table)):
            if shown:
                widget.grid()
            else:
                widget.grid_remove()
        if not table and self.focus_get() in (self.tree, self.search_entry._entry):
            self.focus_set()  # keys must not act on a table or search box that is not on screen
        self.after_idle(self._fit_header)

    def _on_filter(self, label: str) -> None:
        self.filter_key = self._filter_labels.get(label, "all")
        self._refresh_view()

    def _on_search_key(self, _event=None) -> None:
        self._search_text = self.search_entry.get()
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(200, self._refresh_view)

    def _type_label(self, path: str) -> str:
        ext = file_extension(path)
        category = EXT_TO_CAT.get(ext)
        name = t("cat_" + category) if category else t("cat_file")
        return f"{ext.upper()}  •  {name}" if ext else name

    def _info_heading_key(self) -> str:
        if self.view in ("folders", "map"):
            return "col_files"
        if self.view == "dups":
            return "col_group"
        if self.view.startswith("insight:"):
            return self.insights.get(self.view[8:], {}).get("info_col", "col_type")
        return "col_type"

    def _view_rows(self, limit: bool = True) -> list[Row]:
        query = self._search_text.strip().lower()

        def match(path: str) -> bool:
            return not query or query in path.lower()

        view = self.view
        if view == "files":
            rows = [Row(s, p, False, self._type_label(p), m)
                    for s, p, m in self.results.get(self.filter_key, []) if match(p)]
            natural_order = True
        elif view in ("folders", "map"):
            rows = [Row(s, p, True, f"{n:,}", newest)
                    for s, p, n, newest in self.results.get("folders", []) if match(p)]
            natural_order = True
        elif view == "dups":
            rows = []
            for group, (size, files) in enumerate(self.dup_groups or [], start=1):
                keeper = self._dup_keeper(files)
                for path, mtime, _ in files:
                    if match(path):
                        rows.append(Row(size, path, False, f"#{group}  ×{len(files)}", mtime, group, path == keeper))
                if limit and len(rows) >= DUP_ROWS_MAX:
                    break
            return rows
        elif view.startswith("insight:"):
            rows = [r if r.info is not None else
                    r._replace(info=t("cat_folder") if r.is_dir else self._type_label(r.path))
                    for r in self.insights.get(view[8:], {}).get("rows", []) if match(r.path)]
            natural_order = False
        else:
            return []

        if limit and natural_order:
            rows = rows[:TOP_N]
        if self.sort_col != "size" or not self.sort_reverse:
            keys = {
                "size": lambda r: r.size,
                "name": lambda r: os.path.basename(r.path).lower(),
                "info": lambda r: _natural_key(r.info),
                "modified": lambda r: r.mtime or 0,
                "path": lambda r: r.path.lower(),
                "check": lambda r: r.path in self.checked,
            }
            rows = sorted(rows, key=keys[self.sort_col], reverse=self.sort_reverse)
        return rows

    def _refresh_view(self) -> None:
        if self.view == "map":
            self.map_view.schedule_redraw()
        elif self.view == "summary":
            self._render_summary()
        else:
            self._refresh_table()

    def _refresh_table(self) -> None:
        tree = self.tree
        tree.delete(*tree.get_children())
        self.iid_rows.clear()
        self._arrow_rows = {}
        self._icon_rows = {}
        self.expanded = {k for k in self.expanded if self._tree_children(k[1])}  # deleted or emptied folders drop out
        nested = self.view == "folders" or self.view.startswith("insight:")
        pads = self._arrow_pads() if nested else {}
        levels = set()
        count = 0

        def add(row: Row, depth: int, top: str) -> None:
            nonlocal count
            level, _ = check_path_safety(row.path)
            if level == WARN and row.is_dir and is_cache_dir(row.path):
                level = SAFE  # only its contents go, and _delete_checked does not warn about it either
            levels.add(level)
            name = os.path.basename(row.path) or row.path
            if row.keeper:
                name = "★ " + name
            if level == BLOCK:
                name = BLOCK_MARK + " " + name
            elif level == WARN:
                name = "⚠ " + name
            children = self._tree_children(row.path) if nested and row.is_dir else []
            key = (top, row.path)
            is_open = bool(children) and key in self.expanded
            prefix = ""
            if nested and (depth or row.is_dir):
                prefix = pads["none"] * depth + pads[("open" if is_open else "closed") if children else "none"]

            checked = row.path in self.checked
            if checked:
                tags = ["checked"]
            elif row.group:
                tags = ["grp_a" if row.group % 2 else "grp_b"]
            else:
                tags = ["odd" if count % 2 else "even"]
            if level != SAFE:
                tags.append(level)
            elif row.keeper:
                tags.append("keeper")

            # the arrow and the icon's blank stay outside visual(): they are drawn first, at the left of the cell
            iid = tree.insert("", "end", tags=tags, values=(
                CHECK_ON if checked else CHECK_OFF, prefix + self._icon_gap() + visual(name), human_size(row.size),
                visual(row.info or ""), fmt_date(row.mtime), visual(row.path)))
            count += 1
            self.iid_rows[iid] = row
            self._icon_rows[iid] = (self._tree_font.measure(prefix), "folder" if row.is_dir else "file")
            if children:
                self._arrow_rows[iid] = (depth, key)
            if not is_open:
                return
            shown = children[:EXPAND_MAX]
            for node in shown:
                add(self._child_row(row.path, node), depth + 1, top)
            rest = self._tree_node(row.path)[0] - sum(node[0] for node in shown)
            if rest > 0:  # a summary line only: not in iid_rows, so nothing can check, open or delete it
                tree.insert("", "end", tags=["odd" if count % 2 else "even", "other"], values=(
                    "", pads["none"] * (depth + 2) + visual(t("map_other")), human_size(rest), "", "", ""))
                count += 1

        for row in self._view_rows():
            add(row, 0, row.path)
        if not count and self._search_text.strip():
            query, self._search_text = self._search_text, ""
            hidden = bool(self._view_rows())
            self._search_text = query
            if hidden:  # a line only, like map_other: nothing can check or delete it
                tree.insert("", "end", tags=["even", "other"], values=(
                    "", self._icon_gap() + visual(t("search_none", q=query.strip())), "", "", "", ""))
        self._about_key = None
        self._update_legend(levels)

        titles = {"check": "✓", "name": t("col_name"), "size": t("col_size"), "info": t(self._info_heading_key()),
                  "modified": t("col_modified"), "path": t("col_path")}
        for col in COLUMNS:
            arrow = (" ▼" if self.sort_reverse else " ▲") if col == self.sort_col else ""
            tree.heading(col, text=visual(titles[col] + arrow))
        self._update_select_all_btn()
        self._schedule_folder_icons()

    def _refresh_all(self) -> None:
        """After a scan, a deletion or loading the last results: everything that shows them."""
        self._render_insights()
        self._refresh_view()
        self._update_summary()
        self._set_buttons_state()

    def _refresh_table_keep_view(self) -> None:
        tree = self.tree
        rows_before = len(tree.get_children()) or 1
        top = round(tree.yview()[0] * rows_before)  # as a row number: expanding a folder changes the row count
        focus = tree.focus()
        focus_at = tree.index(focus) if focus else -1
        focus_path = self.iid_rows[focus].path if focus in self.iid_rows else None
        selected = {self.iid_rows[i].path for i in tree.selection() if i in self.iid_rows}
        self._refresh_table()
        reselect = [iid for iid, row in self.iid_rows.items() if row.path in selected]
        if reselect:
            tree.selection_set(reselect)
        if focus_path:
            iids = tree.get_children()
            same = iids[focus_at] if 0 <= focus_at < len(iids) else None
            same = same if same in self.iid_rows and self.iid_rows[same].path == focus_path else \
                next((i for i, r in self.iid_rows.items() if r.path == focus_path), None)
            if same:
                tree.focus(same)
        tree.yview_moveto(top / (len(tree.get_children()) or 1))

    def _tree_node(self, path: str) -> list | None:
        if self.tree_root is None or not self.scan_root:
            return None
        try:
            rel = os.path.relpath(path, self.scan_root)
        except ValueError:
            return None
        node = self.tree_root
        for part in ([] if rel == "." else rel.split(os.sep)):
            node = next((c for c in node[2] or [] if c[1] == part), None)
            if node is None:
                return None
        return node

    def _tree_children(self, path: str) -> list:
        node = self._tree_node(path)
        return sorted((c for c in node[2] or [] if c[0] > 0), key=lambda c: c[0], reverse=True) if node else []

    def _child_row(self, parent: str, node: list) -> Row:
        path = os.path.join(parent, node[1])
        is_dir = node[2] is not None
        try:
            mtime = os.lstat(path).st_mtime
        except OSError:
            mtime = None
        return Row(node[0], path, is_dir, t("cat_folder") if is_dir else self._type_label(path), mtime)

    # ---- folder and file icons in the table --------------------------------------------------------------
    # A ttk table shows pictures only in a "tree" column, which this table does not use. So each name starts
    # with a blank as wide as the icon, and small labels holding the icon are laid over those blanks, moved
    # whenever the rows move.

    def _row_images(self) -> tuple | None:
        """({"folder": (normal, selected), "file": (normal, selected)}, size), sized to the table's text."""
        target = self._tree_font.metrics("linespace")
        size = max([s for s in ROW_ICON_SIZES if s <= target] or ROW_ICON_SIZES[:1])
        cached = getattr(self, "_row_imgs", None)
        if cached is None or cached[1] != size:
            try:
                cached = ({kind: (tk.PhotoImage(master=self, file=resource_path(f"{kind}_{size}.png")),
                                  tk.PhotoImage(master=self, file=resource_path(f"{kind}_sel_{size}.png")))
                           for kind in ("folder", "file")}, size)
            except (tk.TclError, OSError):
                cached = (None, size)
            self._row_imgs = cached
        return cached if cached[0] is not None else None

    def _icon_gap(self) -> str:
        """Blanks as wide as an icon and a small space after it."""
        images = self._row_images()
        if images is None:
            return ""
        font, width, text = self._tree_font, images[1] + 6, ""
        for filler in (" ", "\u200a"):  # spaces, then hair spaces for the last pixels
            while font.measure(text + filler) <= width:
                text += filler
        return text

    def _schedule_folder_icons(self, _event=None) -> None:
        if getattr(self, "_icons_job", None) is None:
            self._icons_job = self.after_idle(self._place_folder_icons)

    def _place_folder_icons(self) -> None:
        self._icons_job = None
        tree, labels, used = self.tree, self._icon_labels, 0
        images = self._row_images()
        if images is not None and self._icon_rows:
            icons, size = images
            colors = TREE_COLORS[ctk.get_appearance_mode()]
            chosen = set(tree.selection())
            rows = tree.get_children()
            top, bottom = tree.yview()
            first = max(0, int(top * len(rows)) - 1)
            for iid in rows[first:int(bottom * len(rows)) + 2]:
                if iid not in self._icon_rows:
                    continue
                offset, kind = self._icon_rows[iid]
                normal, selected = icons[kind]
                box = tree.bbox(iid, "name")
                if not box:
                    continue
                x = box[0] + TREE_CELL_PAD + offset
                if x + size > box[0] + box[2]:
                    continue  # the column is too narrow to show it
                if iid in chosen:
                    image, bg = selected, colors["sel"]
                else:
                    tag = next((t for t in tree.item(iid, "tags") if t in ("checked", "odd", "even", "grp_a", "grp_b")),
                               "even")
                    image, bg = normal, colors["bg" if tag == "even" else tag]
                if used == len(labels):
                    labels.append(self._new_icon_label())
                label = labels[used]
                label.configure(image=image, bg=bg)
                label.place(x=x, y=box[1] + (box[3] - size) // 2, width=size, height=size)
                used += 1
        for label in labels[used:]:
            label.place_forget()

    def _new_icon_label(self) -> tk.Label:
        """An icon that behaves like the row under it: clicks, double clicks, menus and scrolling go to the table."""
        label = tk.Label(self.tree, bd=0, highlightthickness=0, padx=0, pady=0)

        def at(event) -> SimpleNamespace:
            return SimpleNamespace(x=label.winfo_x() + event.x, y=label.winfo_y() + event.y, widget=self.tree,
                                   x_root=event.x_root, y_root=event.y_root, state=event.state)

        last_press = [None]

        def press(event) -> None:
            # passing the click on to the table makes Tk forget it, so a double click is recognised here
            e = at(event)
            if last_press[0] is not None and 0 <= event.time - last_press[0] <= 500:
                last_press[0] = None
                self._on_tree_double_click(e)
                return
            last_press[0] = event.time
            self.tree.focus_set()
            self.tree.event_generate("<ButtonPress-1>", x=e.x, y=e.y, state=e.state)
            self.tree.event_generate("<ButtonRelease-1>", x=e.x, y=e.y, state=e.state)

        label.bind("<ButtonPress-1>", press)
        label.bind("<Button-3>", lambda e: self._on_tree_right_click(at(e)))
        label.bind("<MouseWheel>", lambda e: self.tree.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        label.bind("<Button-4>", lambda e: self.tree.yview_scroll(-1, "units"))
        label.bind("<Button-5>", lambda e: self.tree.yview_scroll(1, "units"))
        return label

    def _arrow_pads(self) -> dict[str, str]:
        """The arrow (or a blank) padded to one pixel width, so names line up whatever the glyph widths."""
        font = self._tree_font
        # the arrow sits left of the name in both languages, so it points at the name in both
        glyphs = {"closed": "▸", "open": "▾", "none": ""}
        width = max(font.measure(g) for g in glyphs.values()) + font.measure("  ")
        pads = {}
        for key, text in glyphs.items():
            for filler in (" ", "\u200a"):  # spaces, then hair spaces for the last pixels
                while font.measure(text) < font.measure(text + filler) <= width:
                    text += filler
            pads[key] = text
        return pads

    def _arrow_at(self, x: int, y: int) -> str | None:
        """The row whose expand arrow is at (x, y): at the name cell's left edge, after the indent."""
        iid = self.tree.identify_row(y)
        if iid not in self._arrow_rows or self._column_at(x) != "name":
            return None
        box = self.tree.bbox(iid, "name")
        if not box:
            return None
        pads = self._arrow_pads()
        start = box[0] + TREE_CELL_PAD + self._tree_font.measure(pads["none"] * self._arrow_rows[iid][0])
        return iid if start - 3 <= x <= start + self._tree_font.measure(pads["none"]) else None

    def _toggle_expand(self, iid: str, expand: bool | None = None) -> None:
        key = self._arrow_rows[iid][1]
        if expand is None:
            expand = key not in self.expanded
        if expand != (key in self.expanded):
            if expand:
                self.expanded.add(key)
            else:
                self.expanded.discard(key)
            self._refresh_table_keep_view()

    def _expand_key(self, expand: bool):
        iid = self.tree.focus()
        if iid not in self._arrow_rows:
            return None
        self._toggle_expand(iid, expand)
        return "break"


    def _set_status(self, key: str, **kwargs) -> None:
        self._status = (key, kwargs)
        self._render_status()

    def _render_status(self) -> None:
        key, kwargs = self._status
        self.status_label.set(t(key, **kwargs))

    def _update_summary(self) -> None:
        paths = self._dedupe_checked()  # a checked folder and a checked item inside it count once
        selected = sum(self.checked[p][0] for p in paths)
        self.lbl_scanned.configure(text=human_size(self.scanned_bytes))
        self.lbl_files.configure(text=f"{self.scanned_files:,}")
        self.lbl_selected.set(tn("items_fmt", len(paths), size=human_size(selected)))
        self.lbl_freed.configure(text=human_size(self.freed_bytes))

    def _set_buttons_state(self) -> None:
        busy = self.busy is not None
        delete_state = "normal" if (self.checked and not busy) else "disabled"
        self.start_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if self.busy in ("scan", "hash") else "disabled")
        self.browse_btn.configure(state="disabled" if busy else "normal")
        self.drive_menu.configure(state="disabled" if busy else "normal")
        self.perm_btn.configure(state=delete_state)
        self.trash_btn.configure(state=delete_state if send2trash else "disabled")
        table = self.view not in ("map", "summary")
        menu_states = {1: table, 2: bool(self.checked), 3: self.view == "dups" and bool(self.dup_groups),
                       5: self.scan_info is not None}
        for index, enabled in menu_states.items():
            self.more_menu.entryconfigure(index, state="normal" if enabled else "disabled")
        self._update_clean_button()


    def _column_at(self, x: int) -> str | None:
        col = self.tree.identify_column(x)
        try:
            return self._display_cols[int(col[1:]) - 1]
        except (ValueError, IndexError):
            return None

    def _on_heading_click(self, col: str) -> None:
        if self.view == "dups":  # rows stay grouped by copy
            return
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col, self.sort_reverse = col, col in ("size", "check", "modified")
        self._refresh_table()

    def _on_tree_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return None
        arrow = self._arrow_at(event.x, event.y)
        if arrow:
            self._toggle_expand(arrow)
            return "break"
        if self._column_at(event.x) != "check" or not self._on_check_box(event.x, event.y):
            return None  # a click beside the box only selects the row: a near miss of the arrow never ticks
        iid = self.tree.identify_row(event.y)
        if iid in self.iid_rows:
            row = self.iid_rows[iid]
            self._toggle_entries([(row.path, row.size, row.is_dir)])
            return "break"
        return None

    def _on_check_box(self, x: int, y: int) -> bool:
        """Whether (x, y) is on the tick box, or close enough to it, rather than the blank beside it."""
        box = self.tree.bbox(self.tree.identify_row(y), "check")
        if not box:
            return False
        reach = self._tree_font.measure(CHECK_OFF) // 2 + 6
        return abs(x - (box[0] + box[2] / 2)) <= reach

    def _on_tree_double_click(self, event):
        arrow = self._arrow_at(event.x, event.y)
        if arrow:  # quick clicks on the arrow reach here from the second one on: each one opens or closes it
            self._toggle_expand(arrow)
            return "break"
        if (self.tree.identify_region(event.x, event.y) == "cell" and self._column_at(event.x) != "check"
                and self.tree.identify_row(event.y) in self.iid_rows):
            self._open_location()
        return None

    def _on_tree_right_click(self, event) -> None:
        iid = self.tree.identify_row(event.y)
        if iid in self.iid_rows:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.context_menu.tk_popup(event.x_root, event.y_root)

    def _toggle_entries(self, entries: list[tuple]) -> None:
        """Check / uncheck entries; protected paths can never be checked."""
        turning_on = any(path not in self.checked for path, _, _ in entries)
        blocked = None
        for path, size, is_dir in entries:
            if turning_on:
                level, reason = check_path_safety(path)
                if level == BLOCK:
                    blocked = (path, reason)
                    continue
                self.checked[path] = [size, is_dir]
            else:
                self.checked.pop(path, None)
        if blocked:
            self.bell()
            self._set_status("status_blocked", mark=BLOCK_MARK, name=os.path.basename(blocked[0]) or blocked[0], reason=t(blocked[1]))
        self._after_check_change()

    def _after_check_change(self) -> None:
        if self.view == "map":
            self.map_view.redraw_marks()
        else:
            self._refresh_table_keep_view()
        self._update_summary()
        self._set_buttons_state()

    def _selected_rows(self) -> list[Row]:
        return [self.iid_rows[i] for i in self.tree.selection() if i in self.iid_rows]

    def _toggle_selected_rows(self) -> None:
        rows = self._selected_rows()
        if rows:
            self._toggle_entries([(r.path, r.size, r.is_dir) for r in rows])

    def _toggle_current(self) -> None:
        if self.view == "map":
            if self.map_view.selected:
                self._toggle_entries([self.map_view.selected])
        else:
            self._toggle_selected_rows()

    def _checkable_rows(self) -> list[Row]:
        # never the original ★ of a duplicate group (on any page, not only Duplicates), never a protected path
        keepers = {self._dup_keeper(files) for _, files in self.dup_groups or []}
        return [row for row in self.iid_rows.values()
                if not row.keeper and row.path not in keepers and check_path_safety(row.path)[0] != BLOCK]

    def _check_all_visible(self) -> None:
        for row in self._checkable_rows():
            self.checked[row.path] = [row.size, row.is_dir]
        self._after_check_change()

    def _uncheck_visible(self) -> None:
        # only the rows on screen: checks made on other pages stay
        for row in self.iid_rows.values():
            self.checked.pop(row.path, None)
        self._after_check_change()

    def _all_visible_checked(self) -> bool:
        rows = self._checkable_rows()
        return bool(rows) and all(row.path in self.checked for row in rows)

    def _toggle_all_visible(self) -> None:
        if self._all_visible_checked():
            self._uncheck_visible()
        else:
            self._check_all_visible()

    def _update_select_all_btn(self) -> None:
        self.select_all_btn.configure(text=t("btn_unselect_all" if self._all_visible_checked() else "btn_select_all"),
                                      state="normal" if self._checkable_rows() else "disabled")

    def _uncheck_all(self) -> None:
        self.checked.clear()
        self._after_check_change()

    def _current_entry(self) -> tuple | None:
        """(path, size, is_dir) of the focused row / map tile, else the first checked item."""
        if self.view == "map":
            if self.map_view.selected:
                return self.map_view.selected
        elif self.view != "summary":  # the table is hidden there: its rows are not what the user sees
            focus = self.tree.focus() or next(iter(self.tree.selection()), None)
            if focus in self.iid_rows:
                row = self.iid_rows[focus]
                return row.path, row.size, row.is_dir
            if focus and self.tree.exists(focus):
                return None  # the "smaller items" line: never fall back to some checked item
        if self.checked:
            path, (size, is_dir) = next(iter(self.checked.items()))
            return path, size, is_dir
        return None

    def _open_location(self) -> None:
        entry = self._current_entry()
        if not entry:
            dialogs.showinfo(t("dlg_open_title"), t("dlg_pick_row"), parent=self)
            return
        if not os.path.lexists(entry[0]):
            dialogs.showwarning(t("dlg_open_title"), t("dlg_missing"), parent=self)
            return
        try:
            reveal_in_file_manager(entry[0])
        except OSError as exc:
            dialogs.showerror(t("dlg_open_title"), t("dlg_open_fail", err=exc), parent=self)

    def _copy_path(self) -> None:
        entry = self._current_entry()
        if entry:
            self.clipboard_clear()
            self.clipboard_append(entry[0])
            self._set_status("status_copied", path=shorten_middle(entry[0], 80))

    def _delete_current(self, permanent: bool) -> None:
        """Context menu: delete only the right-clicked item (the other checked items are left alone)."""
        entry = self._current_entry()
        if not entry:
            dialogs.showinfo(t("dlg_nothing_title"), t("dlg_nothing_msg"), parent=self)
            return
        level, reason = check_path_safety(entry[0])
        if level == BLOCK:
            self.bell()
            self._set_status("status_blocked", mark=BLOCK_MARK, name=os.path.basename(entry[0]) or entry[0], reason=t(reason))
            return
        self._delete_checked(permanent, only=entry)


    def _export_csv(self) -> None:
        rows = self._view_rows(limit=False)
        if not rows:
            dialogs.showinfo(t("dlg_export_title"), t("dlg_export_empty"), parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title=t("dlg_export_title"), defaultextension=".csv",
                                            initialfile=f"disk-report-{time.strftime('%Y%m%d-%H%M')}.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig", errors="replace") as fh:  # BOM: Excel opens Arabic correctly
                writer = csv.writer(fh)
                writer.writerow([t("col_name"), t("csv_bytes"), t("col_size"), t(self._info_heading_key()),
                                 t("col_modified"), t("col_path")])
                for row in rows:
                    writer.writerow([_csv_safe(os.path.basename(row.path) or row.path), row.size,
                                     human_size(row.size), _csv_safe(row.info or ""), fmt_date(row.mtime),
                                     _csv_safe(row.path)])
        except OSError as exc:
            dialogs.showerror(t("dlg_export_title"), t("dlg_export_fail", err=exc), parent=self)
            return
        self._set_status("status_exported", path=shorten_middle(path, 80))


    def _dedupe_checked(self) -> list[str]:
        """A checked folder already covers checked items inside it (no double counting)."""
        result: list[str] = []
        for path in sorted(self.checked, key=len):
            if not any(path.startswith(parent + os.sep) for parent in result):
                result.append(path)
        return result

    def _protect_last_copies(self, paths: list[str]) -> list[str]:
        """Duplicate groups whose every copy is about to go: return their keepers (to be spared)."""
        targets = set(paths)

        def going(path: str) -> str | None:
            while path not in targets:
                parent = os.path.dirname(path)
                if parent == path:
                    return None
                path = parent
            return path

        keepers: list[str] = []
        for _size, files in self.dup_groups or []:
            if all(going(f[0]) for f in files):
                # spare the keeper, or a separately checked copy if the keeper only goes with its folder;
                # when every copy only goes with ticked folders, the folder holding the keeper is spared
                keeper = self._dup_keeper(files)
                if keeper not in targets:
                    keeper = next((f[0] for f in files if f[0] in targets), None) or going(keeper)
                if keeper and keeper not in keepers:
                    keepers.append(keeper)
        return keepers

    def _delete_checked(self, permanent: bool, only: tuple | list | None = None) -> None:
        """Delete every checked item, or just `only`: one (path, size, is_dir) or a list of them."""
        if self.busy:
            return
        if only is None and not self.checked:
            dialogs.showinfo(t("dlg_nothing_title"), t("dlg_nothing_msg"), parent=self)
            return
        if not permanent and send2trash is None:
            dialogs.showerror(t("dlg_lib_title"), t("dlg_lib_msg"), parent=self)
            return

        if only is not None:
            candidates = list(only) if isinstance(only, list) else [only]
        else:
            candidates = [(p, *self.checked[p]) for p in self._dedupe_checked()]

        # a duplicate group whose files changed since the check is no longer trusted
        targets = {c[0] for c in candidates}
        stale: list[str] = []
        for group in list(self.dup_groups or []):
            if not any(f[0] in targets for f in group[1]):
                continue
            try:
                unchanged = all(os.stat(f[0]).st_mtime == f[1] for f in group[1])
            except OSError:
                unchanged = False
            if not unchanged:
                stale += [f[0] for f in group[1] if f[0] in targets]
                self.dup_groups.remove(group)
        if stale:
            for path in stale:
                self.checked.pop(path, None)
            candidates = [c for c in candidates if c[0] not in stale]
            lines = "\n".join(f"• {shorten_middle(p, 70)}" for p in stale[:8])
            dialogs.showwarning(t("dlg_stale_title"), t("dlg_stale_msg", n=len(stale), lines=lines), parent=self)
            if not candidates:
                self._after_check_change()
                return

        # never delete every copy of a duplicate
        spared = self._protect_last_copies([c[0] for c in candidates])
        if spared:
            for path in spared:
                self.checked.pop(path, None)
            candidates = [c for c in candidates if c[0] not in spared]
            lines = "\n".join(f"★ {shorten_middle(p, 70)}" for p in spared[:8])
            dialogs.showwarning(t("dlg_lastcopy_title"), t("dlg_lastcopy_msg", n=len(spared), lines=lines),
                                parent=self)

        items, blocked, sensitive, cleans = [], [], [], 0
        for path, size, is_dir in candidates:
            level, reason = check_path_safety(path)
            if level == BLOCK:
                blocked.append((path, reason))
                continue
            emptied = is_dir and is_cache_dir(path)
            if level == WARN and not emptied:
                sensitive.append(path)
            if emptied:
                cleans += 1
            items.append((path, size, is_dir))

        if blocked:
            for path, _ in blocked:
                self.checked.pop(path, None)
            lines = "\n".join(f"• {shorten_middle(p, 70)}  —  {t(r)}" for p, r in blocked[:8])
            dialogs.showwarning(t("dlg_blocked_title"), t("dlg_blocked_msg", n=len(blocked), lines=lines),
                                parent=self)
        guarded = [item for item in items if cfa_blocks(item[0])]  # nothing on Linux: CFA_PATHS is empty
        if guarded:
            lines = "\n".join(f"• {shorten_middle(p, 70)}" for p, _, _ in guarded[:8])
            if not dialogs.askyesno(t("dlg_cfa_title"), t("dlg_cfa_msg", n=len(guarded), lines=lines),
                                    icon="warning", default="no", parent=self):
                items = [item for item in items if item not in guarded]
                sensitive = [p for p in sensitive if not cfa_blocks(p)]
        if not items:
            self._after_check_change()
            return
        if sensitive:
            lines = "\n".join(f"• {shorten_middle(p, 70)}" for p in sensitive[:8])
            if not dialogs.askyesno(t("dlg_sensitive_title"), t("dlg_sensitive_msg", n=len(sensitive), lines=lines),
                                    icon="warning", default="no", parent=self):
                return
        if not permanent:
            risky = [path for path, size, _ in items if trash_may_be_permanent(path, size)]
            if risky:
                lines = "\n".join(f"• {shorten_middle(p, 70)}" for p in risky[:8])
                if not dialogs.askyesno(t("dlg_notrash_title"), t("dlg_notrash_msg", n=len(risky), lines=lines),
                                        icon="warning", default="no", parent=self):
                    return

        previous_status = self._status
        self._set_status("status_checking_use")
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            apps = programs_blocking(items)
        finally:
            self.configure(cursor="")
            self._set_status(previous_status[0], **previous_status[1])
        if apps:
            names = "\n".join(f"• {name}" for name in apps[:10])
            if not dialogs.askyesno(t("dlg_inuse_title"), t("dlg_inuse_msg" if IS_WIN else "dlg_inuse_msg_linux", apps=names), icon="warning",
                                    default="no", parent=self):
                self._set_status("status_inuse_cancel")
                return

        # the confirmation names what goes, so nothing ticked on another screen goes unseen
        total = sum(size for _, size, _ in items)
        listed = "\n".join(f"• {shorten_middle(path, 70)}" for path, _, _ in items[:8])
        if len(items) > 8:
            listed += "\n" + t("dlg_list_more", n=len(items) - 8)
        lines = "\n\n" + listed
        if only is None and self.view != "summary":
            on_screen = {row.path for row in self.iid_rows.values()}
            hidden = sum(1 for path, _, _ in items if path not in on_screen)
            if hidden:
                lines += t("dlg_hidden_note", n=hidden)
        n_dirs = sum(1 for _, _, is_dir in items if is_dir)
        what = t("what_items", n=len(items)) + (t("what_dirs", n=n_dirs) if n_dirs else "")
        clean = t("dlg_clean_note") if cleans else ""
        if permanent:
            ok = dialogs.askyesno(t("dlg_perm_title"), t("dlg_perm_msg", what=what, size=human_size(total), lines=lines, clean=clean),
                                  icon="warning", default="no", parent=self)
        else:
            ok = dialogs.askyesno(t("dlg_trash_title"), t("dlg_trash_msg", what=what, size=human_size(total), lines=lines, clean=clean),
                                  icon="question", default="yes", parent=self)
        if not ok:
            return

        self.busy = "delete"
        self._set_buttons_state()
        self._set_progress(0.0)
        threading.Thread(target=delete_worker, args=(items, permanent, self.msg_q, self.scan_root), daemon=True).start()

    def _apply_deletions(self, entries: list[tuple]) -> None:
        if not entries:
            return
        sep = os.sep
        affected = [e[0] for e in entries]
        freed_list = [(e[0], e[1]) for e in entries]

        def touched(path: str) -> bool:
            return any(path == a or path.startswith(a + sep) for a in affected)

        def freed_inside(folder: str) -> int:
            return sum(f for p, f in freed_list if p == folder or p.startswith(folder + sep))

        def keep_file(path: str) -> bool:
            return not touched(path) or os.path.lexists(path)

        def folder_size(size: int, path: str) -> int | None:
            if touched(path) and not os.path.lexists(path):
                return None
            new = size - freed_inside(path)
            return new if new > 0 else None

        for key, items in self.results.items():
            if key == "folders":
                updated = []
                for size, path, n, newest in items:
                    new = folder_size(size, path)
                    if new is not None:
                        updated.append((new, path, n, newest))
                updated.sort(key=lambda it: it[0], reverse=True)
                self.results[key] = updated
            else:
                self.results[key] = [it for it in items if keep_file(it[1])]

        growth = self.insights.get("growth")
        if growth and "deltas" in growth:
            deltas = {}
            for row in growth["rows"]:
                left = growth["deltas"].get(row.path, 0) - freed_inside(row.path)
                if left > 0 and (not touched(row.path) or os.path.lexists(row.path)):
                    deltas[row.path] = left
            growth["rows"] = [r._replace(info="+" + human_size(deltas[r.path])) for r in growth["rows"]
                              if r.path in deltas]
            growth["deltas"] = deltas
            growth["delta"] = sum(d for p, d in deltas.items()
                                  if not any(p.startswith(q + sep) for q in deltas if q != p))

        for ins in self.insights.values():
            rows = []
            for row in ins["rows"]:
                if row.is_dir:
                    new = folder_size(row.size, row.path)
                    if new is not None:
                        rows.append(row._replace(size=new))
                elif keep_file(row.path):
                    rows.append(row)
            ins["rows"] = rows

        last_copies = set()
        if self.dup_groups:
            groups = []
            for size, files in self.dup_groups:
                files = [f for f in files if keep_file(f[0])]
                if len(files) > 1:
                    groups.append((size, files))
                elif files:
                    last_copies.add(files[0][0])  # its other copies are gone: it must not stay ticked
            self.dup_groups = groups

        for path, freed, _, fully in entries:
            self._tree_apply(path, freed, fully)

        checked = {}
        for path, (size, is_dir) in self.checked.items():
            if path in affected or path in last_copies or (touched(path) and not os.path.lexists(path)):
                continue
            checked[path] = [max(0, size - freed_inside(path)) if is_dir else size, is_dir]
        self.checked = checked
        self.scanned_bytes = max(0, self.scanned_bytes - sum(f for _, f in freed_list))
        self.map_view.after_deletion()

    def _tree_apply(self, path: str, freed: int, fully: bool) -> None:
        if self.tree_root is None or not self.scan_root:
            return
        try:
            rel = os.path.relpath(path, self.scan_root)
        except ValueError:
            return
        parts = [] if rel == "." else rel.split(os.sep)
        node, chain, found = self.tree_root, [self.tree_root], True
        for part in parts:
            nxt = next((c for c in (node[2] or []) if c[1] == part), None)
            if nxt is None:
                found = False
                break
            node = nxt
            chain.append(node)
        if found and fully and len(chain) > 1:
            chain[-2][2].remove(node)
            chain = chain[:-1]
        elif found and node[2]:
            node[2] = [c for c in node[2] if os.path.lexists(os.path.join(path, c[1]))]
        for ancestor in chain:
            ancestor[0] = max(0, ancestor[0] - freed)


    def _on_close(self) -> None:
        if self.busy == "delete" and not dialogs.askyesno(t("dlg_busy_title"), t("dlg_busy_msg"), parent=self):
            return
        if self.busy == "update":
            if not dialogs.askyesno(t("upd_title"), t("upd_busy_close"), parent=self):
                return
            self._update_cancel.set()
            self._update_job.join(60)  # a download stops at once; files being swapped are finished or put back
        self.stop_event.set()
        self.destroy()


def main() -> None:
    if sys.platform == "darwin":
        sys.exit("Disk Space Analyzer runs on Windows and Linux only; macOS is not supported.")
    if not IS_WIN and os.geteuid() == 0:
        # as root, "your home" is /root and every user's folder would look like your own files
        sys.exit("Please run Disk Space Analyzer as your normal user, not as root or with sudo.")
    if IS_WIN:  # own taskbar entry, so Windows shows the app's icon instead of Python's
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
        except (AttributeError, OSError):
            pass
    ctk.set_default_color_theme("blue")
    app = DiskAnalyzerApp()
    if _BIDI is not None:
        app.option_add("*Dialog.msg.wrapLength", "7i")
    app.mainloop()


if __name__ == "__main__":
    main()
