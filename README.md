# cekcoz — Tahtada "çek, çöz" video çözüm sistemi

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Manim](https://img.shields.io/badge/Manim-animasyon-4B8BBE)
![License AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue)

[English](#english)

> **Tahtadaki soruyu çerçevele, sanal kalem soruyu senin yerine çözsün.**
> cekcoz, MEB akıllı tahtalarında (Vestel, Pardus ETAP) öğretmenin parmağıyla seçtiği sorudan, yaklaşık bir dakikada Türkçe seslendirilmiş, adım adım bir çözüm videosu üretir. Video sorunun kendi üzerinde işaretleme yapar: sanal kalem verilenlerin altını çizer, şıkları eler, cevabı daire içine alır; sağ kâğıda el yazısıyla işlemi yazar. Matematik cevapları SymPy ile bağımsız doğrulanır, okunamayan soru için çözüm uydurulmaz.

![Sanal kalem soruyu işaretler, işlemi sağ kâğıda el yazısıyla yazar](docs/ekranlar/video-kalem.png)

**▶ Gerçek bir çözüm videosu** (aşağıda 2 kat hızlı önizleme; sesli tam video için tıkla: [ornek-cozum.mp4](docs/ekranlar/ornek-cozum.mp4), 55 sn):

[![Örnek çözüm: bakteri sayısı oranı sorusu, cevap A) 2](docs/ekranlar/ornek-cozum.gif)](docs/ekranlar/ornek-cozum.mp4)

| Çözüm videosu: sol yarı çözüm, sağ yarı öğretmenin seçtiği soru | Cevap ekranı |
|---|---|
| ![Adım ekranı](docs/ekranlar/video-adim.png) | ![Cevap ekranı](docs/ekranlar/video-cevap.png) |

| Butona dokun: simge listesi | Soruyu parmakla seç | Geçmiş videolar, 👍/👎 |
|---|---|---|
| ![Menü](docs/ekranlar/tahta-menu.png) | ![Soru seç](docs/ekranlar/tahta-soru-sec.png) | ![Geçmiş](docs/ekranlar/tahta-gecmis.png) |

### Öne çıkanlar
- **Tek dokunuş:** tahtada yüzen yuvarlak buton → ✂ Soru seç → ✓ Çöz. Ders akarken sunucu arka planda çalışır; buton yeşile dönünce video hazır.
- **Doğru çözüm önce:** görsel soru güçlü vision modelleriyle (yedekli model sırası) okunur; matematikte cevap **SymPy ile bağımsız doğrulanır**, doğrulanamazsa videoda "Doğrulanmadı" yazar. Okunamayan soru için çözüm uydurulmaz.
- **Sanal kalem:** Matematik/Fizik sorularında kalem sorunun üzerinde altını çizer, daire çizer, açıyı işaretler; kâğıt satırlarındaki eşitlikler LLM'siz yeniden hesaplanır, tutmayan plan onarılır ya da şablona düşer.
- **Manim animasyonu + Türkçe ses:** Matematik/Fizik/Kimya için formüllü animasyon, sözel dersler için slayt video; yerel Türkçe TTS ile seslendirme.
- **Adım adım kontrol:** video bölümlere ayrılır; ◀ Önceki · ⟲ Tekrar · ⏸ Dur · 👍 · 👎 · ✕ butonları her zaman görünür.
- **Öğretmen geri bildirimi:** 👎 "yanlış/eksik çözdü" demektir, loglara ve veritabanına işlenir; 👍 ve 👎 videolar saklanır (👎 olanlar neyin yanlış yapıldığını incelemek için).
- **Gizlilik:** yalnız öğretmenin seçtiği bölge sunucuya gider; tahta istemcisi hafiftir (≈65 MB RAM), eski i3 tahtalarda çalışır.
- **Ölçülebilir:** her işin her aşaması (`vision`, `tts`, `render`, `mux`) süresiyle loglanır.

Anahtar kelimeler: MEB, akıllı tahta, Vestel, Pardus ETAP, Manim, yapay zekâ, soru çözümü, eğitim teknolojisi, Türkçe TTS.

![Demo: soru seçimi ve çözüm videosu](docs/ekranlar/demo.gif)

Öğretmen tahtadaki yüzer butona dokunur → ekran görüntüsü sunucuya gider → sunucu soruyu okur, çözer, (matematikte SymPy ile) doğrular, Türkçe seslendirilmiş MP4 üretir → buton yeşile döner → dokununca video `mpv` ile tam ekran oynar. Ders hiç beklemez.

Bağımsız projedir; başka okul sistemlerine bağlı değildir, dış servisleri (LLM, TTS) yalnız HTTP ile kullanır. Ollama kullanmaz. API anahtarsızdır (`API_TOKEN` boşsa herkes erişir; yalnız güvenilir okul ağında çalıştırın).

## Mimari
```
tahta (PyQt6 buton) ──POST /api/coz──▶ cekcoz-api (FastAPI :8140) ──▶ SQLite WAL kuyruk
                     ◀─GET /api/durum── │                              │
                     ◀─GET /api/video── │                    cekcoz-worker (ayrı süreç)
                                                               ├─ server/ai: OpenAI uyumlu LLM :8317 vision → Solution JSON → SymPy
                                                               ├─ server/tts: EMA uyumlu TTS :8122 (seri, önbellekli)
                                                               └─ server/engines: Matematik/Fizik/Kimya → Manim şablonu
                                                                   (yedek: CLIProxy LLM kodu + AST + ≤2 onarım → slayt)
                                                                   diğer dersler → Pillow slayt + ffmpeg
```
- Kuyruk kalıcıdır; API veya worker yeniden başlasa iş kaybolmaz.
- Okunamayan / güveni düşük soru `failed` olur ("Soru okunamadı…"), çözüm uydurulmaz.
- Doğrulanamayan çözümde videoda "Doğrulanmadı — öğretmen kontrolü önerilir" yazar.
- Manim render alt süreci: temiz ortam (API anahtarı yok), rlimit, toplam süre bütçesi. Ağ yalıtımı **yoktur**.

## Kendi okulunuzda kurulum
**Gereksinimler**
- Ubuntu/Debian sunucu (okul ağından tahtalara erişen), Python 3.12, [uv](https://docs.astral.sh/uv/), `ffmpeg`, `sox`
- Manim için: `libcairo2-dev libpango1.0-dev texlive-latex-extra texlive-fonts-recommended texlive-lang-european dvisvgm`
- OpenAI uyumlu bir **vision LLM uç noktası** (ör. [CLIProxyAPI](https://github.com/router-for-me/CLIProxyAPI); `LLM_BASE_URL`)
- Türkçe TTS: EMA uyumlu (`POST /tts {"metin","hiz"}` → WAV) ya da aynı arayüzü sağlayan başka bir servis (`TTS_URL`)
- Tahtalar: Linux (Pardus ETAP vb.), Python 3.11, SSH erişimi, `mpv`

**Adımlar**
1. `git clone` → `./install.sh` (yalnız kontrol + venv oluşturur).
2. `cp .env.example .env` → `LLM_BASE_URL`, `LLM_API_KEY`, `VISION_MODELS`, `CODEGEN_MODELS`, `TTS_URL` değerlerini kendi ortamınıza göre düzenleyin.
3. systemd: `cekcoz-api.service` ve `cekcoz-worker.service` dosyalarını yollarınıza göre uyarlayıp `/etc/systemd/system/` altına koyun; `sudo systemctl enable --now cekcoz-api cekcoz-worker`.
4. Denetim: `curl -s localhost:8140/api/saglik` (`llm` ve `tts` true olmalı).
5. Her tahta için: `SSHPASS=<parola> client/kur_tahta.sh <tahta_adresi> <sunucu_url> [kullanici=ogretmen]` — örn. `client/kur_tahta.sh tahta-1.local http://sunucu.local:8140`. İstemci `~/cekcoz-istemci` altına (wheelhouse ile çevrimdışı venv), `~/.config/autostart/cekcoz.desktop` ve `~/.config/cekcoz/ayar.json` (`sunucu` adresi) dosyalarını kurar.

## Sunucu işletimi
Örnek yerleşim:
| Yol | İçerik |
|---|---|
| `/opt/cekcoz` | kod + `.venv` (Python 3.12) + `.env` (640 root:cekcoz) |
| `/var/lib/cekcoz` | `data/cekcoz.db`, `outputs/`, `temp/`, `logs/` (sahibi `cekcoz`) |
| `cekcoz-api.service`, `cekcoz-worker.service` | `User=cekcoz`, ayrı ayrı yeniden başlatılabilir |

Güncelleme:
```bash
.venv/bin/pytest -q
sudo rsync -a server/ /opt/cekcoz/server/ && sudo chown -R root:cekcoz /opt/cekcoz/server
sudo systemctl restart cekcoz-api cekcoz-worker
curl -s localhost:8140/api/saglik
```

## Yapılandırma (`.env`)
Önemli anahtarlar: `LLM_BASE_URL`, `LLM_API_KEY` (LLM uç noktası istemci anahtarı), `VISION_MODELS` (virgüllü yedek sırası), `CODEGEN_MODELS` (yedek Manim kodu için LLM modelleri), `TTS_URL`, `TTS_SPEED` (varsayılan 0.85), `MAX_WORKERS`, `JOB_TIMEOUT`, `API_TOKEN` (doluysa istemci `X-Token` gönderir), `RETENTION_DAYS`. Boş değer = varsayılan.

## API
`POST /api/coz` (multipart `image`, `tahta_id`, `istek_id`) · `GET /api/durum/{id}` · `GET /api/video/{id}` (Range) · `GET /api/video/{id}/bilgi` · `POST /api/geri-bildirim/{id}` (JSON `{"tur":"begen"|"begenme"|"yanlis","not":"..."}`, ≤500 kr; `yanlis` = `begenme` olarak kaydedilir; yanıt `{"ok":true,"tur":"<kaydedilen>"}`; tekrar çağrı son değeri yazar; 404 bilinmeyen iş, 422 geçersiz tur) · `GET /api/gecmis?tahta_id=&limit=` (1..200, vars. 20; en yeni önce; her öğe: durum alanları + `topic`, `final_answer`, `geri_bildirim` (`begen`/`begenme`/null), `video_var`, `soru_url`) · `GET /api/is/{id}/soru` (yüklenen soru görseli, JPEG, en uzun kenar ≤800 px; yoksa 404) · `DELETE /api/is/{id}` · `GET /api/saglik`

## Tahta istemcisi
`client/` — PyQt6, yalnız ekran görüntüsü + HTTP; ağır iş yok (RSS ~65 MB, boşta CPU ~0).
Kurulum: `SSHPASS=<parola> client/kur_tahta.sh <tahta_adresi> <sunucu_url>` → `~/cekcoz-istemci` + `~/.config/autostart/cekcoz.desktop`. Ayar `~/.config/cekcoz/ayar.json` (`sunucu`, `token`, `tahta_id`).
Durumlar: kırmızı hazır · sarı işleniyor · yeşil video hazır · turuncu hata. Uzun basma: konumu sıfırla / kapat.
Dokununca simge listesi: ▶ Son video · ✂ Soru seç (donmuş ekranda parmakla çerçeve → ✓ Çöz; Tüm ekran / İptal) · 🕘 Geçmiş (bu tahtanın videoları, soru resmi, 👍/👎, dokun → oynat) · ✕.
Oynatıcı (`client/adim.lua`, mpv): video akar, alt bant hep görünür: ◀ Önceki · ⟲ Tekrar · ⏸ Dur/▶ Devam · 👍 Beğen · 👎 Beğenme (yanlış/eksik) · ✕ Kapat. Videoda sağ yarı soru resmi, sol yarı çözüm (resim yoksa tam genişlik); alt %20 bant için boş.
Saklama: işaretsiz videolar RETENTION_DAYS (7) sonra silinir; 👍 ve 👎 silinmez.

## Sorun giderme
- `journalctl -u cekcoz-worker -f` — `vision model=<m> süre=.. sonuç=HTTP 503` (WARNING) = o model düştü, sıradakine geçildi.
- "Neden bu kadar bekledik?": `journalctl -u cekcoz-worker | grep aşama=` — her işte tek satır: `job <id8> aşama=<vision|dogrulama|tts|render|mux|toplam> süre=<sn> [ek]`; hata: `job <id8> HATA aşama=<ad> süre=<sn> : <detay>`. Süreler `GET /api/video/{id}/bilgi` içinde `sureler`, `model`, `render_yolu` olarak da var.
- Yanlış çözüm bildirimi: `journalctl -u cekcoz-api | grep "GERI BILDIRIM"`; çözümün tam JSON'u `outputs/<job_id>.json`. Saklama: geri bildirim almış (👍 `begen` ya da 👎 `begenme`) işlerin mp4/json/görseli hiç silinmez — 👎 videolar neyin yanlış yapıldığını incelemek için kalır; işaretsizler `RETENTION_DAYS` (7) sonra silinir. Temizlik worker döngüsünde saatte bir çalışır. Videoda sağ yarıda soru görseli görünür (görsel okunamazsa tam genişlik düzen).
- `/api/saglik` `llm:false` → LLM anahtarı / uç nokta; `tts:false` → TTS servisi.
- Tahtada: `~/.cache/cekcoz/istemci.log`.

## Testler
`.venv/bin/pytest -q` (ağsız; gerçek uç testleri elle yapılır).

## English
**cekcoz** lets a teacher frame a question on a classroom smart board with one finger and get back a narrated, step-by-step animated solution video (Turkish voice-over) a short while later.

**How it works:** a lightweight PyQt6 button on the board sends a screenshot of the selected region to a FastAPI server. A worker reads the question with an OpenAI-compatible vision LLM, solves it (math answers are independently verified with SymPy), renders a Manim animation (slides for verbal subjects), adds TTS audio, and the board plays the MP4 with `mpv`.

**Features:** one-tap workflow, persistent SQLite job queue, fallback model chain, SymPy verification ("not verified" label otherwise), step controls, teacher thumbs up/down feedback, per-stage timing logs, only the selected region leaves the board. UI and narration are in Turkish.

**Quick start:** see "Kendi okulunuzda kurulum" above: `./install.sh`, copy `.env.example` to `.env` (set `LLM_BASE_URL`, `TTS_URL`), run the systemd units, then `client/kur_tahta.sh <board_host> <server_url>` for each board.

**License:** [AGPL-3.0](LICENSE).

## Lisans
GNU AGPL-3.0 — bkz. [LICENSE](LICENSE).
