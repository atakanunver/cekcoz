# cekcoz — Tahtada "çek, çöz" video çözüm sistemi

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
`POST /api/coz` (multipart `image`, `tahta_id`, `istek_id`) · `GET /api/durum/{id}` · `GET /api/video/{id}` (Range) · `GET /api/video/{id}/bilgi` · `POST /api/geri-bildirim/{id}` (JSON `{"tur":"yanlis","not":"..."}`, ≤500 kr; aynı iş için tekrar = güncelleme; `/api/gecmis` her işte `geri_bildirim` gösterir) · `GET /api/gecmis` · `DELETE /api/is/{id}` · `GET /api/saglik`

## Tahta istemcisi (fenlab)
`client/` — PyQt6, yalnız ekran görüntüsü + HTTP; ağır iş yok (RSS ~65 MB, boşta CPU ~0).
Kurulum Farabi'den: `SSHPASS=<parola> client/kur_fenlab.sh` → `~/cekcoz-istemci` (wheelhouse ile çevrimdışı venv) + `~/.config/autostart/cekcoz.desktop`. Ayar `~/.config/cekcoz/ayar.json`.
Durumlar: kırmızı hazır · sarı işleniyor · yeşil video hazır · turuncu hata (dokununca kırmızı). Uzun basma: konumu sıfırla / kapat.
Adım adım oynatma (`client/adim.lua`, mpv): video her adım (MP4 bölümü) sonunda durur; alttaki bantta ◀ Önceki · ⟲ Tekrar · ▶ Devam · ✕ Kapat. Oynarken ekrana dokunmak da duraklatır. Sunucu videonun alt %20'sini bu bant için boş bırakır.

## Sorun giderme
- `journalctl -u cekcoz-worker -f` — `vision model=<m> süre=.. sonuç=HTTP 503` (WARNING) = o model düştü, sıradakine geçildi.
- "Neden bu kadar bekledik?": `journalctl -u cekcoz-worker | grep aşama=` — her işte tek satır: `job <id8> aşama=<vision|dogrulama|tts|render|mux|toplam> süre=<sn> [ek]`; hata: `job <id8> HATA aşama=<ad> süre=<sn> : <detay>`. Süreler `GET /api/video/{id}/bilgi` içinde `sureler`, `model`, `render_yolu` olarak da var.
- Yanlış çözüm bildirimi: `journalctl -u cekcoz-api | grep "GERI BILDIRIM"`; çözümün tam JSON'u `outputs/<job_id>.json`. Geri bildirimli işlerin görseli/json/mp4'ü temizlikte silinmez.
- `/api/saglik` `llm:false` → CLIProxy anahtarı / servis; `tts:false` → bilgehan `ema-tts`.
- Tahtada: `~/.cache/cekcoz/istemci.log`.

## Testler
`.venv/bin/pytest -q` (ağsız; gerçek uç testleri elle yapılır).
