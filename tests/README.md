# Tests

[العربية](#الاختبارات)

This app deletes files, so a small mistake in the code can cost someone their data. These tests check, automatically, that the app still behaves safely after any change. You don't need them to use the app; they are for anyone who changes the code.

## How to run

From the project folder:

```
python tests/run_tests.py
```

It runs the tests for your system (Windows or Linux) and shows which passed. The tests make their own files in a temporary folder inside tests, delete only those, and never touch your own files or the app's real settings. On a Linux server without a screen, run them with xvfb-run.

## What each test checks

- test_review: the fixes from both safety reviews: recent files inside cache folders are kept, duplicates inside programs and code projects are left alone, anything that changed since the scan is not deleted, and a folder swapped for a link never sends the delete somewhere else.
- test_review3: the fixes from the third review: no duplicates searched in the Recycle Bin, a file just extracted into a cache is kept, the last copy of a duplicate is never left ticked, and keys never act on a table that is not on screen.
- test_review4: a drive that does not answer (a disconnected network drive) no longer holds up the window, an update keeps a renamed exe's name, the start-up clean-up never removes an update being downloaded, and the WSL and Docker notes say their disk files do not shrink by themselves.
- test_safety2: system folders and other users' folders are protected, and a file that turned into a folder or a link is refused.
- test_fixes: one copy of every duplicate is always kept, links are removed without touching what they point to, and only the chosen item is deleted from the right-click menu.
- test_caution: nothing is ticked by default, and emptying a cache keeps what was used in the last day (the last 7 days in the Temp folder).
- test_cfa: when Windows Security's controlled folder access is on, nothing in the folders it protects is suggested for clean-up, and deleting there first says Windows will block it.
- test_inuse: a file held open by another program is reported with that program's name, and answering "No" deletes nothing (Windows).
- test_linux: Arabic text shows correctly, the in-use check works, and Linux system folders are protected (Linux).
- test_accuracy: well-known folders are recognised and the totals on the "Free up space" screen are correct.
- test_phase1: the "Free up space" screen and its clean-up button, and loading the last scan.
- test_v2: scanning, duplicate search and deleting, from start to end.
- test_downloads: old installers are found even when the Downloads folder was moved.
- test_expand: the arrow on folder rows opens a folder in place, and a folder listed twice opens only where you click; the items inside can be ticked and deleted, protected ones never, and a folder ticked with an item inside it is counted once (Windows).
- test_summary_head: the "Free up space" headline fits the page at the smallest window size, also when there is nothing to clean, in both languages.
- test_system_items: the hibernation file, virtual memory, the component store and the installer cache are explained when picked; a WSL disk shows its distro's name, Docker's own disk counts as Docker, a button copies the steps to shrink the disk, and every known item's line fits the window.
- test_locked_places: under that note, a card names the places the scan was not allowed to open (restore points, the search index...), those you can shrink first and, after a gap, those to leave, each with what to do, and counts the other folders; each line fits the window in both languages.
- test_unseen_space: a whole-drive scan says, under the drive bar, how much used space it could not see, from 1 GB up and in both languages, with a link to Windows' storage settings on Windows; a folder scan says nothing.
- test_folder_icons: folder and file rows show their icon on every visible row, lighter on a selected row, moving with the rows when they scroll; a click, double click or right click on the icon acts on its row; the Arabic table keeps the English column order; a click beside the tick box does not tick.
- test_hardlinks: a file with hard links (one file reachable from two folders) is counted once in the totals, in the largest files and among duplicates. On Windows, the folder reader gives the same entries as os.scandir, plus each file's ID.
- test_modern and test_nav: the window, its sidebar, and the back and forward buttons.
- test_page_rows: a suggestion page lists the same rows its sidebar total counts: a search stays on its page and says when it hides everything, "Big old files" leaves out program files and the 1980 placeholder date, empty files are not suggested, and a cache folder inside a program's data has no warning mark.
- test_select_all: the "Select all" button above the tables: nothing is ticked until it is clicked, protected items and the original of each duplicate are never selected, "Unselect all" clears only the rows on screen, and the top row still fits a small window.
- test_self_update: the Windows app installs only the exact published file, swaps its own files in place or puts them all back, deletes the old version's files only after the new one starts, and touches nothing else in its folder.
- test_updates: the app never goes online by itself; "Check for updates" asks once when clicked, offers a newer version only, and says so plainly when there is no connection.

---

<div dir="rtl">

## الاختبارات

هذا البرنامج يحذف ملفات، وأي خطأ صغير في الكود قد يُفقد أحدهم بياناته. هذه الاختبارات تتحقق تلقائياً من أن البرنامج ما زال يتصرف بأمان بعد أي تعديل. لا تحتاجها لاستخدام البرنامج، فهي لمن يعدّل الكود.

### طريقة التشغيل

من مجلد المشروع:

<div dir="ltr">

```
python tests/run_tests.py
```

</div>

يشغّل الاختبارات الخاصة بنظامك (Windows أو Linux) ويعرض ما نجح منها. تُنشئ الاختبارات ملفاتها في مجلد مؤقت داخل tests، ولا تحذف إلا هذه الملفات، ولا تلمس ملفاتك ولا إعدادات البرنامج الحقيقية. على خادم Linux بلا شاشة شغّلها عبر xvfb-run.

### ماذا يفحص كل اختبار

- test_review: إصلاحات مراجعتَي الأمان: تبقى الملفات الحديثة داخل مجلدات الذاكرة المؤقتة، ولا تُمس المكررات داخل البرامج ومشاريع الكود، ولا يُحذف ما تغيّر منذ الفحص، والمجلد الذي استُبدل باختصار لا يوجّه الحذف إلى مكان آخر.
- test_review3: إصلاحات المراجعة الثالثة: لا يُبحث عن المكررات داخل سلة المهملات، والملف المستخرج حديثاً في الذاكرة المؤقتة يبقى، وآخر نسخة من ملف مكرر لا تبقى محددة، والمفاتيح لا تعمل على جدول غير ظاهر.
- test_review4: القرص الذي لا يستجيب (مثل قرص شبكة مفصول) لم يعد يؤخر فتح النافذة، والتحديث يحافظ على اسم ملف exe إن غيّره المستخدم، والتنظيف عند بدء البرنامج لا يحذف تحديثاً قيد التنزيل، وشرح WSL وDocker يوضح أن ملف القرص لا يصغر وحده.
- test_safety2: مجلدات النظام ومجلدات المستخدمين الآخرين محمية، والملف الذي صار مجلداً أو اختصاراً يُرفض حذفه.
- test_fixes: تبقى دائماً نسخة من كل ملف مكرر، وتُحذف الاختصارات دون المساس بما تشير إليه، ولا يُحذف من قائمة الزر الأيمن إلا العنصر المختار.
- test_caution: لا شيء محدد مسبقاً، وتفريغ الذاكرة المؤقتة يُبقي ما استُخدم في آخر يوم (وآخر 7 أيام في مجلد Temp).
- test_cfa: عندما تكون «حماية المجلدات» في أمان Windows مفعّلة، لا يُقترح تنظيف شيء داخل المجلدات التي تحميها، ويُخبرك البرنامج قبل محاولة الحذف هناك.
- test_inuse: الملف الذي يفتحه برنامج آخر يُذكر معه اسم البرنامج، والإجابة بـ«لا» لا تحذف شيئاً (Windows).
- test_linux: العربية تظهر صحيحة، وفحص الملفات المستخدمة يعمل، ومجلدات نظام Linux محمية (Linux).
- test_accuracy: المجلدات المعروفة يُتعرّف عليها، والمجاميع في شاشة «وفّر مساحة» صحيحة.
- test_phase1: شاشة «وفّر مساحة» وزر التنظيف فيها، وتحميل نتائج آخر فحص.
- test_v2: الفحص والبحث عن المكررات والحذف، من البداية إلى النهاية.
- test_downloads: ملفات التثبيت القديمة تُكتشف حتى لو نُقل مجلد التنزيلات.
- test_expand: السهم بجانب المجلد يفتحه في مكانه، والمجلد الظاهر مرتين يُفتح حيث تضغط فقط، وما بداخله يمكن تحديده وحذفه إلا المحمي منه، والمجلد المحدد مع عنصر بداخله يُحسب مرة واحدة (Windows).
- test_summary_head: عنوان «وفّر مساحة» يتسع للصفحة في أصغر حجم للنافذة، حتى عندما لا يوجد شيء للتنظيف، باللغتين.
- test_system_items: ملف السبات والذاكرة الافتراضية ومخزن المكوّنات وذاكرة المثبّتات تُشرح عند اختيارها، وقرص WSL يظهر معه اسم توزيعته، وقرص Docker الخاص يُعرف بأنه Docker، وزر ينسخ خطوات تصغير القرص، وتتسع أسطر كل العناصر المعروفة للنافذة.
- test_locked_places: تحت تلك الملاحظة بطاقة تذكر الأماكن التي لم يُسمح للفحص بفتحها (نقاط الاستعادة، فهرس البحث...)، ما يمكن تصغيره أولاً ثم بعد فراغ ما يُترك، مع ما يُفعل بكل منها، وتعدّ باقي المجلدات؛ وكل سطر يتسع للنافذة باللغتين.
- test_unseen_space: عند فحص قرص كامل يذكر البرنامج تحت شريط القرص المساحة المستخدمة التي لم يستطع رؤيتها، من 1 GB فأكثر وباللغتين، ومعها رابط لإعدادات التخزين في ويندوز، ولا يذكرها عند فحص مجلد.
- test_folder_icons: صفوف المجلدات والملفات تُظهر أيقونتها في كل صف ظاهر، وأفتح على الصف المحدد، وتتحرك مع الصفوف عند التمرير؛ والنقر أو النقر المزدوج أو الزر الأيمن على الأيقونة يعمل على صفها؛ والجدول العربي بنفس ترتيب أعمدة الإنجليزي؛ والنقر بجانب مربع التحديد لا يحدده.
- test_hardlinks: الملف المرتبط بروابط صلبة (ملف واحد يظهر في مجلدين) يُحسب مرة واحدة في المجموع وفي أكبر الملفات وفي المكررات. وعلى Windows يتأكد أن قارئ المجلدات يعطي نفس ما يعطيه os.scandir ومعه رقم كل ملف.
- test_modern وtest_nav: النافذة وشريطها الجانبي وزرّا الرجوع والتقدم.
- test_page_rows: ما تعرضه صفحة الاقتراح هو نفسه ما يحسبه رقمها في الشريط الجانبي: البحث يبقى في صفحته ويقول إذا أخفى كل شيء، و«ملفات ضخمة قديمة» لا تضم ملفات البرامج ولا الملفات ذات تاريخ 1980 الوهمي، ولا تُقترح الملفات الفارغة، ومجلد الكاش داخل بيانات برنامج بلا علامة تحذير.
- test_select_all: زر «تحديد الكل» أعلى الجداول: لا يُحدَّد شيء قبل الضغط عليه، ولا تُحدَّد أبداً العناصر المحمية ولا النسخة الأصلية من كل ملف مكرر، و«إلغاء تحديد الكل» لا يلغي إلا الصفوف الظاهرة، والصف العلوي يتسع في النافذة الصغيرة.
- test_self_update: برنامج Windows لا يثبّت إلا الملف المنشور نفسه، ويستبدل ملفاته في مكانها أو يعيدها كلها كما كانت، ولا يحذف ملفات الإصدار القديم إلا بعد أن يعمل الجديد، ولا يلمس أي شيء آخر في مجلده.
- test_updates: البرنامج لا يتصل بالإنترنت من تلقاء نفسه؛ «التحقق من وجود تحديث» يسأل مرة واحدة عند الضغط، ولا يعرض إلا إصداراً أحدث، ويخبرك بوضوح عند عدم وجود اتصال.

</div>
