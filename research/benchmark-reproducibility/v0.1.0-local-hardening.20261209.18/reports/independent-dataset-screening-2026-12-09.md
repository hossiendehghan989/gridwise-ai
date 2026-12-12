# ممیزی منابع مستقل دادهٔ مسکونی برای اعتبارسنجی مدل WPuQ

**نتیجهٔ اصلی: هیچ‌یک از ده منبع بررسی‌شده هنوز همهٔ دروازه‌های منشأ و پروتکل را نمی‌گذراند.** بنابراین فعلاً مجموعه‌داده‌ای برای ارزیابی مستقلِ بدون ابهام و منطبق با مدل منجمد WPuQ تأیید نشده است. در این ممیزی هیچ مدل یا خط‌مبنایی امتیازدهی، برازش، تنظیم یا کالیبره نشد.

مدل منجمد به ورودی بومی ۱۵دقیقه‌ای با معنای توان اکتیو متوسط بر حسب W نیاز دارد. ویژگی‌هایش وقفه‌های ۱، ۴ و ۹۶ نمونه، میانگین چهار مشاهدهٔ پیشین، و ساعت/روز هفتهٔ محلی Europe/Berlin به‌علاوهٔ ماه هستند. تبدیل روشن واحد مانند kW به W قابل‌قبول است؛ بازنمونه‌گیری زمانی، حدس دربارهٔ timezone/DST، پرکردن شکاف‌ها یا عوض‌کردن معنای هدف را نمی‌توان بی‌سروصدا انجام داد.

## نزدیک‌ترین گزینه‌ها

**۱. دیتاست ۱٬۰۰۰ خانوار اسلواکی — قوی‌ترین نامزد، اما مشروط.** رکورد نسخهٔ ۲ در Mendeley و مقالهٔ همراه می‌گویند هر خانوار یک نقطهٔ مصرف کل خانه است و آرایهٔ هدف «میانگین توان اکتیو» را در ۹۶ بازهٔ ۱۵دقیقه‌ای در روز ثبت می‌کند. واحد kW است؛ ضرب در ۱٬۰۰۰ تبدیل مستقیم واحد به W می‌دهد و نیازی به بازنمونه‌گیری نیست. دسترسی عمومی و مجوز CC BY 4.0 روشن‌اند. DOI نسخه‌دار و API رسمی هم هش SHA-256 فایل‌ها را ارائه می‌کنند.[1] [2] [3]

مانع دقیق این گزینه، **معنای زمانیِ اعلام‌نشده** است: مستندات فقط تاریخ روز و موقعیت‌های 00:00 تا 23:45 را نشان می‌دهند، اما نمی‌گویند زمان محلی اسلواکی است یا UTC؛ همچنین نحوهٔ نمایش ساعت‌های حذف‌شده/تکراری DST، روزهای ناقص، مقادیر تهی و روزهای گمشده را مشخص نمی‌کنند. این ابهام مستقیماً وقفهٔ ۹۶تایی و ویژگی‌های ساعت/روز هفته را نامطمئن می‌کند. برای عبور، ناشر یا شرکت توزیع‌کننده باید معنای timezone و سیاست DST و کامل‌بودن آرایه‌ها را روشن کند؛ سپس باید نسخهٔ ۲ و هش فایل‌های انتخابی از API رسمی در manifest ثبت شوند. تا آن زمان گزینه «مشروط» است، نه تأییدشده.

**۲. دیتاست سوئیس، ۲٬۴۴۷ محل اندازه‌گیری — نامزد مشروط دوم.** رکورد رسمی Zenodo نسخهٔ v1، مجوز CC BY 4.0 و آرشیو `dataset.zip` با اندازه و MD5 رسمی را مشخص می‌کند. مقاله timestamp را آغاز هر بازهٔ ۱۵دقیقه‌ای در UTC تعریف می‌کند؛ می‌توان UTC را حفظ کرد و به‌طور قطعی برای ویژگی‌های محلی به Europe/Berlin تبدیل کرد. مقدارهای خام انرژی بازه‌ای هستند: اگر هدف را واردات از شبکه تعریف کنیم، تبدیل `kWh × 4,000` به توان متوسط W از نظر واحد قابل‌ردیابی است.[4] [5]

مانع‌ها این‌جا فقط منشأ داده نیستند: مجموعه، خانهٔ مستقلِ کل را تضمین نمی‌کند و محل‌هایی مانند آپارتمان، فضای مشترک، پمپ حرارتی و تجهیزات دیگر را هم دارد. داده، انرژی واردشده و تزریق‌شده به شبکه را جدا می‌کند؛ پروتکل WPuQ مشخص نکرده هدف مقایسه «واردات» است یا توان خالص یا بار کل خانه. پوشش زمانی هم بین کنتورها متفاوت است و داده‌های تهی/قطع‌شده و حذف سال مربوط به PV دیده می‌شود. پیش از هر امتیازدهی باید قاعدهٔ انتخاب نوع کنتور، تعریف واردات در برابر توان خالص، پنجره‌های معتبر و رفتار با داده‌های ناقص از قبل تثبیت شود. در غیر این صورت سازگاری هدف ثابت نشده است.

## هشت منبع دیگر و دلیل عبور نکردن

- **Low Carbon London:** بار کل خانه دارد، اما دادهٔ رسمی نیم‌ساعته و بر حسب kWh برای هر بازه است، نه توان ۱۵دقیقه‌ای W. زمان GMT مستند است، ولی انتقال آن به تقویم محلی برلین و DST در پروتکل منجمد تعریف نشده. مسیر UK Data Service ثبت‌نام و دسترسی Safeguarded می‌خواهد و راهنمایش بازتوزیع مجموعه را منع می‌کند؛ رکورد/راهنمای بررسی‌شده checksum رسمی ارائه نمی‌کند. نسخهٔ London Datastore با CC BY 4.0 را نباید با شروط مجموعهٔ Safeguarded در UKDS یکی دانست.[6] [7] [8]
- **Ausgrid Solar Home:** دادهٔ نیم‌ساعته دارد؛ رکورد عمومی CC BY 3.0 AU را می‌گوید، اما فایل جاریِ قابل‌دریافت، نسخه و checksum تثبیت‌شده، واحد/هدف دقیق W و قواعد timezone/DST از اسناد رسمی بررسی‌شده روشن نیستند. cadence نیز با ۱۵دقیقهٔ بومی سازگار نیست.[9]
- **CER Smart Metering Trial ایرلند:** دادهٔ نیم‌ساعتهٔ kWh است. DOI نسخه و MD5 فایل‌های رسمی موجود است، اما دسترسی نیازمند درخواست و تأیید نهادی است و مجوز استفاده/تکثیر محدودیت‌های جدی دارد؛ از جمله منع برخی ابزارهای آنلاین/هوش مصنوعی بدون مجوز قبلی. بنابراین هم cadence و هم دسترسی/مجوز مانع‌اند.[10] [11]
- **Pecan Street Dataport:** تنها منبع از این هشت مورد است که محصول ۱۵دقیقه‌ای رسمی دارد، اما مجوز رایگان دانشگاهی به وابستگی دانشگاهی و پژوهش غیرتجاری محدود است؛ گزینهٔ تجاری مجوزی است. checksum یا نسخهٔ تغییرناپذیرِ خروجی کاربرمحور پیدا نشد و مستندات رسمی فیلد دقیقِ توان کل خانه، واحد و قواعد timezone/DST را به‌طور کافی تثبیت نمی‌کنند.[12] [13]
- **UK-DALE:** دادهٔ واقعیِ توان کل خانه بر حسب W دارد، اما با cadence یک‌ثانیه؛ ورود آن به پروتکل نیازمند تجمیع قطعی تا ۱۵ دقیقه و انتخاب خانه است. دسترسی و CC BY 4.0 روشن‌اند و DOI/شناسهٔ آرشیو دارد، اما checksum رسمی برای فایل‌ها پیدا نشد.[14] [15]
- **AMPds2:** نسخهٔ عمومی و مجوز CC BY 4.0، همراه با DOI و MD5 فایل، مستند است؛ اما دادهٔ بومی یک‌دقیقه‌ای است و مقاله `P` را توان واقعی لحظه‌ای با واحد VAR معرفی می‌کند، نه توان متوسط ۱۵دقیقه‌ای بر حسب W. بنابراین هدف و cadence منطبق نیستند.[16] [17]
- **UMass Smart dataset:** منبع رسمی دادهٔ ریزشبکه، اندازه‌گیری یک‌دقیقه‌ای توان متوسط را توصیف می‌کند، نه سری ۱۵دقیقه‌ای بومی. timezone/DST، واحد/فیلد دقیق و checksum یا شناسهٔ نسخهٔ تغییرناپذیر در اسناد بررسی‌شده تثبیت نشده‌اند.[18]
- **REDD:** مقالهٔ رسمی دادهٔ موجِ کل خانه با نرخ ۱۵ kHz و داده‌های مدارات/پریزها در Hz را توصیف می‌کند؛ نه هدف ۱۵دقیقه‌ای بومی. مسیر MIT برای فایل/راهنما در زمان بررسی قابل‌دسترسی نبود و مجوز، نسخهٔ دقیق و checksum رسمی روشن نشدند.[19]

## تصمیم فعلی

فعلاً **هیچ امتیازدهی انجام نشود**. نخستین کار کم‌ریسک، گرفتن پاسخ مستند از ناشر/توزیع‌کنندهٔ دیتاست اسلواکی دربارهٔ timezone و DST و شکل داده در روزهای تغییر ساعت است؛ این گزینه از نظر cadence و معنای هدف نزدیک‌ترین مورد به مدل است. اگر آن پاسخ در دسترس نباشد، دیتاست سوئیس گزینهٔ بعدی است، اما فقط پس از تثبیت تعریف هدف و قاعدهٔ گزینش کنتورها/پنجره‌های داده.

فایل محلی بستهٔ `.14` دوباره hash شد و همچنان با مقدار مورد انتظار تطبیق دارد: `df112b0d9ba31672298046e815ac32777378d1010fa544cf1c2654557e669e23`. GitHub یا Hugging Face تغییر نکردند. یادداشت: checkout اصلی `/workspace/gridwise-ai` در زمان بررسی دارای تغییرات و فایل‌های بدون‌ردیابی بود؛ در این ممیزی هیچ‌کدام تغییر داده نشدند.

## منابع

[1]: https://data.mendeley.com/datasets/pns69yxgrp/2 "Mendeley Data: Slovak 1,000-household dataset, version 2"
[2]: https://pmc.ncbi.nlm.nih.gov/articles/PMC10522930/ "Data in Brief: description and data dictionary for the Slovak household dataset"
[3]: https://data.mendeley.com/public-api/datasets/pns69yxgrp "Official Mendeley dataset API and file-level hashes"
[4]: https://zenodo.org/records/21398769 "Zenodo: Swiss residential electricity load profiles, version 1"
[5]: https://arxiv.org/pdf/2607.19294 "ETH Zurich/EKZ: Swiss residential load dataset paper and data dictionary"
[6]: https://discover.ukdataservice.ac.uk/doi?sn=7857-1 "UK Data Service: Low Carbon London dataset record"
[7]: https://doc.ukdataservice.ac.uk/doc/7857/mrdoc/pdf/7857_userguide.pdf "UK Data Service: Low Carbon London user guide"
[8]: https://data.london.gov.uk/dataset/smartmeter-energy-consumption-data-in-london-households-vqm0d "London Datastore: smart-meter energy consumption data"
[9]: https://data.gov.au/data/dataset/5ab48b70-5e99-47d3-9193-5c34a2676d93 "Australian Government: Ausgrid Solar Home Electricity Data catalog record"
[10]: https://dataverse-ucd.4science.cloud/api/datasets/:persistentId/?persistentId=doi:10.7929/ISSDA/BX59EU "ISSDA Dataverse: CER Smart Metering Trial version and file metadata"
[11]: https://www.ucd.ie/issda/t4media/ISSDA_Data_Request_Form_for_Research_Purposes_Pseudonymised_Datasets.docx "ISSDA: research-purpose data request and license form"
[12]: https://www.pecanstreet.org/dataport/licenses/ "Pecan Street: Dataport license options"
[13]: https://www.pecanstreet.org/wp-content/uploads/2025/02/Pecan-Street-Data-Sheet-Feb-2025.pdf "Pecan Street: official February 2025 data sheet"
[14]: https://ukerc.rl.ac.uk/cgi-bin/dataDiscover.pl?Action=detail&dataid=7d78f943-f9fe-413b-af52-1816f9d968b0 "UKERC Energy Data Centre: UK-DALE official record"
[15]: https://data.ceda.ac.uk/edc/d1/7d78f943-f9fe-413b-af52-1816f9d968b0/documents/ReadMe_DALE-2017.html "UK-DALE: official April 2017 release README"
[16]: https://dataverse.harvard.edu/api/datasets/:persistentId/versions/3.1?persistentId=doi:10.7910/DVN/FIE0S4 "Harvard Dataverse: AMPds2 version 3.1 metadata and file checksum"
[17]: https://www.nature.com/articles/sdata201637 "Scientific Data: AMPds2 dataset description"
[18]: https://traces.cs.umass.edu/docs/traces/smartstar/ "UMass Trace Repository: Smart* official dataset documentation"
[19]: https://zicokolter.com/publications/kolter2011redd.pdf "REDD: official dataset paper and sampling descriptions"
