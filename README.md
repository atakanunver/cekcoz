# cekcoz — Tahtada "çek, çöz" video çözüm sistemi

> **MEB akıllı tahtaları (Vestel, Pardus ETAP) için tek dokunuşla soru çözüm videosu.**
> Öğretmen tahtadaki soruyu parmağıyla çerçeveler; birkaç on saniye sonra Türkçe seslendirilmiş, adım adım animasyonlu çözüm videosu tahtada oynar.

| Çözüm videosu: sol yarı çözüm, sağ yarı öğretmenin seçtiği soru | Cevap ekranı |
|---|---|
| ![Adım ekranı](docs/ekranlar/video-adim.png) | ![Cevap ekranı](docs/ekranlar/video-cevap.png) |

| Butona dokun: simge listesi | Soruyu parmakla seç | Geçmiş videolar, 👍/👎 |
|---|---|---|
| ![Menü](docs/ekranlar/tahta-menu.png) | ![Soru seç](docs/ekranlar/tahta-soru-sec.png) | ![Geçmiş](docs/ekranlar/tahta-gecmis.png) |

### Öne çıkanlar
- **Tek dokunuş:** tahtada yüzen yuvarlak buton → ✂ Soru seç → ✓ Çöz. Ders akarken sunucu arka planda çalışır; buton yeşile dönünce video hazır.
- **Doğru çözüm önce:** görsel soru güçlü vision modelleriyle (yedekli model sırası) okunur; matematikte cevap **SymPy ile bağımsız doğrulanır**, doğrulanamazsa videoda "Doğrulanmadı" yazar. Okunamayan soru için çözüm uydurulmaz.
- **Manim animasyonu + Türkçe ses:** Matematik/Fizik/Kimya için formüllü animasyon, sözel dersler için slayt video; yerel Türkçe TTS ile seslendirme.
- **Adım adım kontrol:** video bölümlere ayrılır; ◀ Önceki · ⟲ Tekrar · ⏸ Dur · 👍 · 👎 · ✕ butonları her zaman görünür.
- **Öğretmen geri bildirimi:** 👎 "yanlış/eksik çözdü" demektir, loglara ve veritabanına işlenir; 👎 videolar 1 gün sonra silinir, 👍 videolar saklanır.
- **Gizlilik:** yalnız öğretmenin seçtiği bölge sunucuya gider; tahta istemcisi hafiftir (≈65 MB RAM), eski i3 tahtalarda çalışır.
- **Ölçülebilir:** her işin her aşaması (`vision`, `tts`, `render`, `mux`) süresiyle loglanır.

Anahtar kelimeler: MEB, akıllı tahta, Vestel, Pardus ETAP, Manim, yapay zekâ, soru çözümü, eğitim teknolojisi, Türkçe TTS.

Öğretmen tahtadaki yüzer butona dokunur → ekran görüntüsü sunucuya gider → sunucu soruyu okur, çözer, (matematikte SymPy ile) doğrular, Türkçe seslendirilmiş MP4 üretir → buton yeşile döner → dokununca video `mpv` ile tam ekran oynar. Ders hiç beklemez.

Bağımsız projedir; Farabi/NOVA koduna bağlı değildir, onların servislerini yalnız HTTP ile kullanır. Ollama kullanmaz. API anahtarsızdır (kullanıcı kararı, 2026-12-03).

## Mimari
```
tahta (PyQt6 buton) ──POST /api/coz──▶ cekcoz-api (FastAPI :8140) ──▶ SQLite WAL kuyruk
                     ◀─GET /api/durum── │                              │
                     ◀─GET /api/video── │                    cekcoz-worker (ayrı süreç)
                                                               ├─ server/ai: CLIProxy :8317 vision → Solution JSON → SymPy
                                                               ├─ server/tts: EMA TTS bilgehan:8122 (seri, önbellekli)
                                                               └─ server/engines: Matematik/Fizik/Kimya → Manim şablonu
                                                                   (yedek: CLIProxy LLM kodu + AST + ≤2 onarım → slayt)
                                                                   diğer dersler → Pillow slayt + ffmpeg
```
- Kuyruk kalıcıdır; API veya worker yeniden başlasa iş kaybolmaz.
- Okunamayan / güveni düşük soru `failed` olur ("Soru okunamadı…"), çözüm uydurulmaz.
- Doğrulanamayan çözümde videoda "Doğrulanmadı — öğretmen kontrolü önerilir" yazar.
- Manim render alt süreci: temiz ortam (API anahtarı yok), rlimit, toplam süre bütçesi. Ağ yalıtımı **yoktur**.

## Sunucu (Farabi)
| Yol | İçerik |
|---|---|
| `/opt/cekcoz` | kod + `.venv` (Python 3.12, `/opt/cekcoz/python`) + `.env` (640 root:cekcoz) |
| `/var/lib/cekcoz` | `data/cekcoz.db`, `outputs/`, `temp/`, `logs/` (sahibi `cekcoz`) |
| `cekcoz-api.service`, `cekcoz-worker.service` | `User=cekcoz`, ayrı ayrı yeniden başlatılabilir |

Güncelleme (geliştirme kopyası `/home/ata/cekcoz`):
```bash
cd /home/ata/cekcoz && .venv/bin/pytest -q
sudo rsync -a server/ /opt/cekcoz/server/ && sudo chown -R root:cekcoz /opt/cekcoz/server
sudo systemctl restart cekcoz-api cekcoz-worker
curl -s localhost:8140/api/saglik
```
Sıfırdan kurulum: sistem paketleri (`libcairo2-dev libpango1.0-dev texlive-latex-extra texlive-fonts-recommended texlive-lang-european dvisvgm sox ffmpeg`), `install.sh` (yalnız kontrol + venv), `.env.example` → `/opt/cekcoz/.env`.

## Yapılandırma (`.env`)
Önemli anahtarlar: `LLM_BASE_URL`, `LLM_API_KEY` (CLIProxy istemci anahtarı), `VISION_MODELS` (virgüllü yedek sırası), `CODEGEN_MODELS` (yedek Manim kodu için CLIProxy modelleri), `TTS_URL`, `TTS_SPEED` (varsayılan 0.85), `MAX_WORKERS`, `JOB_TIMEOUT`, `API_TOKEN` (doluysa istemci `X-Token` gönderir), `RETENTION_DAYS`. Boş değer = varsayılan.

## API
`POST /api/coz` (multipart `image`, `tahta_id`, `istek_id`) · `GET /api/durum/{id}` · `GET /api/video/{id}` (Range) · `GET /api/video/{id}/bilgi` · `POST /api/geri-bildirim/{id}` (JSON `{"tur":"begen"|"begenme"|"yanlis","not":"..."}`, ≤500 kr; `yanlis` = `begenme` olarak kaydedilir; yanıt `{"ok":true,"tur":"<kaydedilen>"}`; tekrar çağrı son değeri yazar; 404 bilinmeyen iş, 422 geçersiz tur) · `GET /api/gecmis?tahta_id=&limit=` (1..200, vars. 20; en yeni önce; her öğe: durum alanları + `topic`, `final_answer`, `geri_bildirim` (`begen`/`begenme`/null), `video_var`, `soru_url`) · `GET /api/is/{id}/soru` (yüklenen soru görseli, JPEG, en uzun kenar ≤800 px; yoksa 404) · `DELETE /api/is/{id}` · `GET /api/saglik`

## Tahta istemcisi (fenlab)
`client/` — PyQt6, yalnız ekran görüntüsü + HTTP; ağır iş yok (RSS ~65 MB, boşta CPU ~0).
Kurulum Farabi'den: `SSHPASS=<parola> client/kur_fenlab.sh` → `~/cekcoz-istemci` (wheelhouse ile çevrimdışı venv) + `~/.config/autostart/cekcoz.desktop`. Ayar `~/.config/cekcoz/ayar.json`.
Durumlar: kırmızı hazır · sarı işleniyor · yeşil video hazır · turuncu hata. Uzun basma: konumu sıfırla / kapat.
Dokununca simge listesi: ▶ Son video · ✂ Soru seç (donmuş ekranda parmakla çerçeve → ✓ Çöz; Tüm ekran / İptal) · 🕘 Geçmiş (bu tahtanın videoları, soru resmi, 👍/👎, dokun → oynat) · ✕.
Oynatıcı (`client/adim.lua`, mpv): video akar, alt bant hep görünür: ◀ Önceki · ⟲ Tekrar · ⏸ Dur/▶ Devam · 👍 Beğen · 👎 Beğenme (yanlış/eksik) · ✕ Kapat. Videoda sağ yarı soru resmi, sol yarı çözüm (resim yoksa tam genişlik); alt %20 bant için boş.
Saklama: 👎 1 gün sonra, işaretsiz RETENTION_DAYS (7) sonra silinir; 👍 silinmez.

## Sorun giderme
- `journalctl -u cekcoz-worker -f` — `vision model=<m> süre=.. sonuç=HTTP 503` (WARNING) = o model düştü, sıradakine geçildi.
- "Neden bu kadar bekledik?": `journalctl -u cekcoz-worker | grep aşama=` — her işte tek satır: `job <id8> aşama=<vision|dogrulama|tts|render|mux|toplam> süre=<sn> [ek]`; hata: `job <id8> HATA aşama=<ad> süre=<sn> : <detay>`. Süreler `GET /api/video/{id}/bilgi` içinde `sureler`, `model`, `render_yolu` olarak da var.
- Yanlış çözüm bildirimi: `journalctl -u cekcoz-api | grep "GERI BILDIRIM"`; çözümün tam JSON'u `outputs/<job_id>.json`. Saklama: 👍 (`begen`) işlerin mp4/json/görseli hiç silinmez; 👎 (`begenme`) olanlarınki geri bildirimden 24 saat sonra silinir (DB satırı ve log kalır); işaretsizler `RETENTION_DAYS` (7) sonra silinir. Temizlik worker döngüsünde saatte bir çalışır. Videoda sağ üstte soru görseli görünür (görsel okunamazsa eski düzen).
- `/api/saglik` `llm:false` → CLIProxy anahtarı / servis; `tts:false` → bilgehan `ema-tts`.
- Tahtada: `~/.cache/cekcoz/istemci.log`.

## Testler
`.venv/bin/pytest -q` (ağsız; gerçek uç testleri elle yapılır).
