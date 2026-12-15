# DECISIONS

## 2026-12-03 - Mimari: API + kalıcı SQLite kuyruk + ayrı worker
Ne yapıldı: FastAPI yalnız iş kabul eder; video üretimi `cekcoz-worker` sürecinde, SQLite WAL kuyruğu (`BEGIN IMMEDIATE` + lease) ile.
Neden: Tahta beklemesin, API/worker bağımsız yeniden başlatılabilsin, iş kaybolmasın. Docker/mikroservis gereksiz.

## 2026-12-03 - Vision: CLIProxy, yedekli model listesi
Ne yapıldı: Görsel okuma CLIProxy (:8317) üzerinden `VISION_MODELS` sırasıyla; 403/404/429/5xx → sıradaki model.
Neden: Yüklü Ollama modeli (`farabi:latest`, qwen3moe) görsel okuyamıyor; vision'lı qwen3.8'i yüklemek canlı modeli GPU'dan atar. Antigravity aynı gün 403 TOS verdi → tek sağlayıcıya bağlı kalınmaz.

## 2026-12-03 - Manim: şablon önce, LLM yedek, en sonda slayt
Ne yapıldı: Çözüm JSON'u güvenilir Manim şablonuyla çizilir (veri çalışma anında okunur, koda gömülmez). Şablon düşerse Ollama kodu + AST beyaz liste + ≤2 onarım, o da düşerse slayt videosu. Tümüne tek süre bütçesi (JOB_TIMEOUT-60).
Neden: LLM'in yazdığı Manim kodu kırılgan (canlı denemede yerel model 2 onarımda düzelmedi) ve güvenilmeyen kod; öğretmen her durumda video almalı.

## 2026-12-03 - TTS sesi render öncesi güvenilir süreçte üretilir
Ne yapıldı: EMA TTS çağrıları worker'da, seri (flock), önbellekli; render alt süreci sesleri hash ile diskteki dosyadan alır (`PrecomputedService`).
Neden: EMA zil/acil anons ile paylaşımlı ve bellek sınırlı; render alt süreci API anahtarı ve TTS'e erişim olmadan çalışsın.

## 2026-12-03 - SymPy süre sınırı SIGALRM ile
Ne yapıldı: multiprocessing yerine `signal.setitimer`.
Neden: Worker işleri daemon süreçte çalıştırıyor; daemon süreç çocuk açamaz ("daemonic processes are not allowed to have children") → doğrulama sessizce hep başarısızdı.

## 2026-12-03 - Dağıtım /opt + ayrı kullanıcı
Ne yapıldı: Kod `/opt/cekcoz`, veri `/var/lib/cekcoz`, `User=cekcoz`, Python 3.12 `/opt/cekcoz/python`'a kopyalandı.
Neden: `/home/ata` 750; servis kullanıcısı oraya erişemez ve erişmemeli. Sistem Python'u 3.14 (manim tekerlekleri için 3.12 gerekli).

## 2026-12-03 - Yedek Manim kodu CLIProxy'de, Ollama kullanılmaz
Ne yapıldı: codegen `CODEGEN_MODELS` (gpt-6-luna → copilot/claude-sonnet-5.5 → claude-sonnet-5-5) ile CLIProxy'ye taşındı; Ollama referansları kaldırıldı. API_TOKEN boş bırakıldı.
Neden: Yerel `farabi:latest` Manim 0.22 API'sini uydurdu (2 onarımda düzelmedi, 85 sn, paylaşımlı okul LLM'ini meşgul etti); gpt-6-luna ilk denemede render edilebilir kod verdi (39 sn). Anahtarsız API kullanıcı kararı.

## 2026-12-03 - Adım adım oynatma: MP4 bölümleri + mpv Lua
Ne yapıldı: Sunucu her adımı MP4 CHAPTER olarak işaretler (şablon `renderer.time` kaydeder, slayt süreleri bilir); istemci `adim.lua` sıradaki bölüme 0,15 sn kala durur, alt bantta Önceki/Tekrar/Devam/Kapat. TTS hızı 0.85 + adım sonu 1,5 sn bekleme.
Neden: Öğretmen geri bildirimi: anlatım hızlı, adımlara geri dönmek istiyor. Bölüm sınırında durmak bir sonraki adımın ilk karesini gösteriyordu; sınırdan hemen önce durmak biten adımı ekranda tutar. Whisper testinde 1.0 hızda "x" yutuluyordu, 0.85'te kayıp yok.

## 2026-12-03 - Soru çözümü gemini-4-hydrogen-xhigh'e taşındı
Ne yapıldı: `VISION_MODELS` = gemini-4-hydrogen-xhigh → copilot/gemini-4-hydrogen → copilot/claude-sonnet-5.5 → gpt-6-luna (son yedek).
Neden: Öğretmen tahtada gpt-6-luna'nın yanlış çözdüğü soruyu bildirdi (8 eş dikdörtgen: 48 dedi, doğrusu 36). Aynı iki geometri sorusunda ilk üç model 3/3 doğru (güven ≥0.8); gpt-6-luna 2 denemede bir doğru, bir boş cevap. gpt-6.x-sol/astra CLIProxy'de 503.

## 2026-12-03 - Sürekli oynatma, aşama süre logları, "yanlış" geri bildirimi, Manim 720p
Ne yapıldı: Oynatıcı adım sonunda durmaz, alt bant hep görünür (Önceki/Tekrar/Dur-Devam/Yanlış/Kapat). Worker her aşamayı `job <id8> aşama=<ad> süre=..` diye loglar, süreler meta_json `sureler`'de. `POST /api/geri-bildirim/{id}` → `geri_bildirim` tablosu + WARNING log; çözüm JSON'u `outputs/<id>.json`, işaretli işler temizlikten muaf. Manim 1280x720 (slayt 1080p kaldı).
Neden: Öğretmen geri bildirimi (adımda durma yerine akış + dur butonu; yanlış çözümü bildirme). Ölçüm: tahtadan bir iş 95 sn (vision 60, render 33); httpx satırlarından aşama süreleri okunamıyordu. 720p kullanıcı kararı; yeni ölçümde aynı soru 42,6 sn (vision 18,4, render 21,3).

## 2026-12-03 - Bölge seçimi, geçmiş, 👍/👎 ve saklama
Ne yapıldı: Buton dokunuşu simge listesi açar (Son video / Soru seç / Geçmiş). Soru seç: donmuş ekranda çerçeve → yalnız kırpıntı gönderilir. Videoda sağ üstte soru resmi (Manim/slayt içinde, ek kodlama yok). Geri bildirim begen/begenme (eski "yanlis" = begenme). 👎 1 gün, işaretsiz 7 gün sonra silinir, 👍 süresiz.
Neden: Öğretmen isteği (pratik tek dokunuş, geçmişi izleme, yanlış/eksik çözümü işaretleme). Kırpıntı buluta giden ekran verisini de azaltır. Simgeler QPainter/ASS vektörüyle çizilir: Pardus'ta renkli emoji yazı tipi garanti değil.

## 2026-12-08 - Kalem yolu: soru görselinin üzerinde sanal kalemle çözüm (Matematik/Fizik)
Ne yapıldı: `server/kalem/`. Kalem planı (işaretler + el yazısı satırları, 0-1000 koordinat) ayrı vision çağrısıyla, çözüm çağrısıyla AYNI ANDA arka planda istenir; Tesseract kelime kutuları da paralel okunur. Render: plan → sayısal eşitlik denetimi (LLM'siz, `dogrula.py`; hata varsa tek onarım turu) → iki bağımsız çözümün cevap karşılaştırması → alt çizgi/daire kutularının OCR kelimelerine hizalanması → her bölüm ayrı Manim sürecinde paralel render (`PARCA=k`, önceki bölümler anında kurulur) → ffmpeg concat + MP4 bölümleri. Her hatada mevcut Manim şablonuna düşülür. Worker sınırı 8→20 çekirdek, 6→16 GB.
Neden: Öğretmen isteği (soru üzerinde kalemle çözüm). Ölçüm (5 eski soru, 5/5 doğru): tek süreç render ~26 sn → paralel ~8 sn; canlı ilk iş 27,3 sn (eski şablon medyanı ~33 sn). Gemini nokta koordinatları yeterince isabetli, OCR yalnız kutu hizalaması için (metni bozuyor). Paralel planın ek beklemesi 3-13 sn. Kare denetimi (render karesini vision'a gösterip düzeltme) denendi: iş başına ~20 sn, 5/5 denemede düzeltme bulmadı → kaldırıldı (kullanıcı kararı); etiket çakışması sahnede kesin yerleştirmeyle çözülüyor. İki bağımsız çözüm uyuşursa "doğrulandı" sayılır (SymPy çoğu geometri sorusunu doğrulayamıyordu).

## 2026-12-09 - Manim şablonu da bölüm başına paralel; birleştirmede ses doldurma
Ne yapıldı: `server/engines/paralel.py` (şablon ve kalem yolu ortak): `render_et` her bölümü `PARCA=k` ile ayrı süreçte çizer; şablon önceki adımları Manim'in atlama kipiyle (`renderer.skip_animations` + `_original_skipping_status`) kare yazmadan kurar ve atlamadan çıkarken sahne saatini sıfırlar. `birlestir` her bölümün sesini görüntü süresine kadar sessizlikle doldurup ayrı birleştirir, sonra tek seferde paketler.
Neden: Gerçekçi Fizik sorusunda şablon render'ı 17,0 → 11,7 sn. Kök neden (iki hata): (1) Manim bir bölümün sesini son sesin bittiği yerde keser, görüntü daha uzundur; doğrudan concat sonraki bölümlerin sesini giderek erkene kaydırıyordu (kalem videolarında 5 bölümde 2,7 sn ölçüldü, 2026-12-08 23:40–00:02 arası). (2) Atlama kipinden çıkarken saat sıfırlanmazsa ses atlanan süre kadar geç yerleşir. Test: paralel çıktının ses başlangıçları tek süreçli render ile karşılaştırılır (`assert_ses_senkron`).

## 2026-12-09 - Ortak formül önbelleği + bölümde görünmeyen adımlar kurulmaz
Ne yapıldı: Şablon `TEX_ONBELLEK` (= `data/tex_onbellek`; TEMP_DIR değil, temizlik orayı siler) verilince formül SVG'lerini süreçler ve işler arasında paylaşır: derleme her süreçte kendi tex klasöründe, hazır SVG ortak klasöre `os.replace` ile atomik konur. `PARCA=k` bölümü yalnız k-1. adımı (atlama kipinde) ve k. adımı kurar; daha öncekiler k. bölümün başında ekranda olmadığı için hiç kurulmaz (LaTeX derlenmez).
Neden: Paralel bölümler aynı anda başladığından ortak önbellek tek iş içinde az kazandırıyordu; asıl israf k. bölümün 1..k-1 adımlarının tüm formüllerini derlemesiydi. Gerçekçi Fizik sorusu: 17,0 (tek süreç) → 11,7 (paralel) → 9,5 sn (önbellek boş) / 9,1 sn (dolu). Canlı Kimya: toplam 27,1 → 19,5 sn. Dikiş + ses senkron testleri paralel çıktıyı tek süreçli render ile karşılaştırır.
Not: `DELETE /api/is/{id}` yalnız kuyruktaki/işlenen işi iptal eder; tamamlanmış işi silmez.

## 2026-12-09 - Haftalık geri bildirim raporu API'si
Ne yapıldı: `GET /api/rapor/haftalik?hafta=YYYY-Www` (`server/api/rapor.py`): Türkiye saatine göre pazartesi–pazar; toplamlar, ders/tahta/çözüm yolu bazında 👍/👎, 👎 listesi, çözülemeyen istek nedenleri, 8 haftalık eğilim. Tahta kimliksiz ya da adında "test" geçen istekler sayılmaz (`deneme_haric`). Farabi panosu (`/cekcoz-rapor`, Eğitim > Çek Çöz) bu uçtan okur.
Neden: Öğretmen geri bildirimi kalite ölçütü. Pano `ata` ile çalışır, cekcoz veritabanı yalnız `cekcoz`'a açık → veri HTTP ile verilir. Denemeler ayıklanmazsa geçen hafta 55 isteğin 16'sı deneme olarak sayılıyordu.

## 2026-12-09 - Branşa özel kalem şablonları, İngilizce ses, 👎 saklama
Ne yapıldı: Kalem yolu her derse açıldı; plan istemi branş dinamiği taşır (İngilizce: ipucu kelimeler, şık anlamları alt alta, yanlış şıkların üstü çizilir, son adımda çözülmüş cümle İngilizce okunup çevrilir; Türkçe/Edebiyat: kilit cümle, eleme; Tarih/Coğrafya/Biyoloji: anahtar bilgi, kavram notu, eleme). Yeni işaret `ustu_ciz`. İşaretler OCR'a metinle oturtulur (`metin` alanı; I/l/1 aynı sayılır), iki satıra yayılan çizgi satır başına bölünür, kesilen son şıklar soru kutusuna katılır. Anlatımdaki `[en]…[/en]` Kokoro (bf_emma, kokoro-onnx, Farabi CPU) ile okunur. 👎 alan videolar silinmez. Slayt yedeği: başlık taşmaz, şıklar alt alta, geniş soru üstte.
Neden: Öğretmen 2 İngilizce soruya 👎 verdi; cevaplar doğruydu, sorun sunumdu (başlık soruya taşıyor, şıklar yan yana, İngilizce Türkçe sesle okunuyor). Küçük görsellerde (350x417) modelin kutuları yarım-bir satır kayıyor; metinle tutturma bunu çözdü (cevap dairesi B'den C'ye). Kokoro bilgehan'a servis yerine cekcoz içinde: Farabi CPU'da 10 sn ses 2,2 sn, 650 MB; bilgehan RAM'i dar, CPU'su yavaş (kullanıcı onayı).

## 2026-12-09 - İngilizce ses: Amerikan erkek (am_michael), hız 0.8
Ne yapıldı: Kokoro sesi `bf_emma` (İngiliz kadın, 0.9) → `am_michael` (Amerikan erkek, 0.8, en-us).
Neden: Kullanıcı isteği — Amerikan İngilizcesi, erkek sesi, lise öğrencisi düzeyine uygun yavaş okuma. Kokoro'nun en kaliteli Amerikan erkek sesleri am_michael / am_fenrir / am_puck; örnekleri Müdür PC'de.

## 2026-12-09 - Türkçe okunuş düzeltici (EMA öncesi)
Ne yapıldı: `server/tts/okunus.py` Türkçe parçaları EMA'ya göndermeden önce okunuşa çevirir: tek harf (ünlüye virgül, ünsüz adı ikilenmiş ünlüyle "bee şıkkı"), Roma rakamı (bağlamda; "I. öncül" -> "birinci öncül", "XV. yüzyıl" -> "on beşinci yüzyıl"), kesir ("3/4" -> "dörtte üç"), ·/× -> çarpı, ²/³, birimler, okul kısaltmaları (TBMM, DNA, pH, MÖ...).
Neden: Öğretmen şikâyeti (şıklar bozuk okunuyor). EMA sesi bilgehan Whisper STT ile dinlenerek ölçüldü: 14 tipik ifadenin 11'i bozuktu ("B şıkkı" -> "5 ıkkı", "Yalnız III" -> "ı ı", "DNA ve RNA" -> anlamsız), düzeltmeden sonra 14/14 doğru. EMA deposu #14: tek harfler modelin bilinen zayıflığı; yazar harf adını yazmayı öneriyor. normalizer-tr 0.8.2 (bilgehan) #10'u çözmüş ama bağlamlı tek harf ve Roma rakamını çözmüyor.

## 2026-12-09 - Türkçe TTS: Edge TTS (tr-TR-AhmetNeural), EMA yedek; Google iptal
Ne yapıldı: `TTS_ENGINE=edge` (`server/tts/edge.py`, `edge-tts` paketi, `EDGE_TTS_HIZ=+0%`). Edge hata verirse (engel/ağ/protokol) Türkçe parçalar EMA'ya düşer; İngilizce `[en]…[/en]` Kokoro'da kaldı. MEB TLS denetimi için `/etc/ssl/meb-ca-bundle.pem` edge-tts'in certifi bağlamına eklenir (doğrulama kapatılmadı). Google Cloud TTS kodu/anahtarı kaldırıldı.
Neden: Kullanıcı kulak testinde Google Chirp 3 HD'yi EMA'dan iyi bulmadı; Edge Ahmet seçildi ("biraz hızlandır": örnekteki -%10 yerine +0%). Edge ücretsiz ama resmî olmayan Microsoft uç noktası: kapanabilir/engellenebilir, ticari kullanıma uygun değil; bu yüzden EMA yedeği şart. Python 3.13+ MEB sertifikasını katı doğrulamada reddeder; canlı venv 3.12. Canlı ölçüm: 5 cümlelik işte TTS 9,4 sn, toplam 35,8 sn. Önceki Google/Chirp kararı (aynı gün) geçersiz.

## 2026-12-09 - Kalem: cevap şıkkı etiketi OCR'da yoksa komşu şıklardan konumlanır
Ne yapıldı: `server/kalem/satirlar.py` `_eksik_sik_konumu`: cevap `X) …` ise ve Tesseract "X)" etiketini okuyamadıysa (kenarda/kesik), OCR'daki diğer şık etiketlerinden (yan yana: y ortak, x sıra numarasına doğrusal; alt alta: tersi) kutu bulunur. Etiket OCR'da varsa eski metin yolu çalışır.
Neden: Fenlab'ta kırmızı daire şıkkın ~yarım satır üstünde kaldı. Kök neden: "A)" OCR'a girmedi (B)5, C)6… girdi), metin eşleşmesi düştü ve modelin kutusu (şık satırının ~50 birim üstü, x de kaymış) olduğu gibi kullanıldı. Aynı görselle yeniden üretildi: model kutusu [744,57,785,103] → hizalı [817,164,865,225] (kutu "A) 4" üzerine oturdu, üst üste bindirilerek doğrulandı).

## 2026-12-09 - Vision: Sonnet 5.5 başta; doğrudan Google yedeği; Edge TTS paralel
Ne yapıldı: `VISION_MODELS` canlı sırası `copilot/claude-sonnet-5.5` başta, `google/gemini-3-flash-preview` yedek (`.env`; `gemini-4-hydrogen-xhigh` 429 verdiği, `copilot/gemini-4-hydrogen` çıkarıldığı için). `google/` önekli modeller `server/ai/vision.py` `_chat` ile doğrudan Google OpenAI uyumlu uç noktaya, `GEMINI_API_KEYS`'ten rastgele anahtarla gider. Edge TTS cümleleri 4 eşzamanlı bağlantıyla üretilir (`edge.py` `PARALEL`).
Neden: Aynı fenlab sorusunda (üçgen alan oranı, cevap C) Sonnet 5.5 benzerlik/ortak yükseklikle lise yöntemiyle çözdü, vision 14,7 sn, toplam 44,6 sn; Google flash sinüs/kosinüs teoremiyle çözdü, vision 40,2 sn, toplam 72,6 sn. Edge paralel: 10 cümle 20-38 sn -> ~7 sn.

## 2026-12-10 - Soru kutusu doğrulaması, küçük kırpıntı büyütme, tahtalar 1280x720
Ne yapıldı: `plan.temizle` `soru_kutusu`'nu aralık dışı (<0, >1000), ters ya da görselin %25'inden küçükse geçersiz sayıp tüm görseli kullanır (uyarı logu); kutu plan log satırına yazılır. `/api/coz` kısa kenarı 1000 px'ten küçük yüklemeleri en fazla 4 kat LANCZOS ile büyütür. 7 açık tahta 1280x720'ye sabitlendi (lightdm `display-setup-script`, `cinnamon-monitors.xml` `chattr +i`, `xrandr` `root:etapadmin 750`; kayıt: wiki `logs/2026-12-10-tahta-cozunurluk-1280x720.md`).
Neden: 12-A'da kutu görselin köşesine, 9-B'de `[100,50,510,1230]` (piksel/oran karışmış) geldi; soru yarım kesilip 3 kat büyütülerek bulanık gösterildi. Tahtalar 1360x768/1920x1080/1280x720 karışıktı, kırpıntı boyutu değişiyordu. Kutu 0-1000 içinde ama yanlışsa (şıklar dışarıda) hâlâ korumasız.

## 2026-12-10 - Kalem: hizalama sonrası kutu ayıklama, etiketten cevap dairesi, plan kaydı
Ne yapıldı: `satirlar.hizala` sonrası `plan.kutulari_ayikla` ters (y1<=y0), 0-1000 dışı kutulu daire/alt-üst çizgiyi atar, geçersiz `cevap_kutusu`'nu siler (ayıklama hizalamadan SONRA: OCR metin eşleşmesi bozuk kutuyu önce düzeltebilsin). Cevap şıklıysa ve `cevap_kutusu` yoksa daire OCR metin/etiket eşleşmesinden eklenir (konum tahmini yok). Her kalem işi `OUTPUT_DIR/<id>.plan.json` ({ham, hizali}) yazar; 👍/👎 alınca diğer çıktılar gibi saklanır.
Neden: Modelin kutuları bozuk gelebiliyor (x/y ters, y1<y0, x ~65 birim kaymış); OCR eşleşmezse bozuk kutu denetimsiz çiziliyordu (videoda cevap dairesi "değeri"ne düştü). Ham plan kaydedilmediği için neden sonradan görülemiyordu.

## 2026-12-11 - Evren vision yedekleri ve aynı soruda model rotasyonu
Ne yapıldı: CLIProxy üzerinden zaten iki anahtarla bağlı Evren vision modelleri (`qwen3.8-flash-next`, `gemma-4-31b`, `deepseek-v4.1-flash`) canlı `VISION_MODELS` sırasına 3–5. sıraya eklendi (`glm-5.3` image_url desteklemiyor). `POST /api/coz` beyaz kenarlığı kırpılmış 64-bit dHash (`files.dhash`, `jobs.gorsel_hash`) kaydeder; `processor._tekrar_modelleri` son 30 dk'da aynı tahtadan Hamming ≤ 12 benzer görsel geldiyse `vision.model_sirala` ile kullanılmamış modelleri öne alıp hem `vision.solve_image`'a hem `kalem.baslat`'a geçirir.
Neden: Öğretmen beğenmediği/yanlış çözülen soruyu tekrar gönderdiğinde aynı model aynı hatayı yineliyordu; 2. gönderimde Google Gemini 3 Flash, 3.+ gönderimde Evren modelleri devreye girer. Ölçüm: beyaz kenarlık kırpılmış dHash aynı sorunun farklı kırpmalarında 0–10/64, farklı sorularda 22–26/64; Evren vision şema uyumu `qwen3.8-flash-next` 19,6 sn, `gemma-4-31b` 33,8 sn, `deepseek-v4.1-flash` 52,6 sn (üçü de geçerli JSON + doğru cevap).

## 2026-12-15 - Sokratik İpucu modu, portal yayın API'si ve bitiş ekranı QR
Ne yapıldı: `Solution` ve `kalem/plan.py`'ye opsiyonel `ipucu` alanı eklendi; kalem, Manim şablonu ve slayt motorları doluysa ilk MP4 bölümü olarak `"İpucu"` üretir. `client/adim.lua` `"İpucu"` bölümü sonunda otomatik duraklatır (`▶ Tam Çözümü Aç` / `⟲ İpucunu Tekrar`). `server/utils/qr.py` (saf Python, sıfır dış bağımlılık) ve yalnız `completed` + `begen` işleri sunan `server/api/yayin.py` (`/api/yayin`, `/api/yayin/{id}`, `/video`, `/soru`) eklendi; `PORTAL_VIDEO_URL` ayarlıysa `begen` geri bildirimi ve yayın detayı `yayin_url` + QR matrisi döner, `adim.lua` bitiş ekranında sağ üstte ASS vektör QR çizer.
Neden: Sınıfta öğretmen önce ipucunu gösterip öğrencileri düşündürebilsin, ardından tek dokunuşla tam çözümü açabilsin; beğenilen tahta çözümleri okul portalında kategorik yayınlansın ve öğrenciler dersten sonra bitiş ekranındaki QR ile evde izleyebilsin. Okul-özel alan adı koda gömülmedi (`PORTAL_VIDEO_URL` yalnız `.env`'de); istemciye ek Python bağımlılığı konmadı.
