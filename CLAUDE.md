# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

cekcoz: akıllı tahtada öğretmenin seçtiği sorudan Türkçe seslendirilmiş, adım adım çözüm videosu (MP4) üreten sistem. Repo HERKESE AÇIK (GitHub `atakanunver/cekcoz`, AGPL-3.0) — okul-özel adres/parola/anahtar koda veya `.env.example`'a yazılmaz; okul değerleri yalnız `/opt/cekcoz/.env`'de.

## Komutlar

```bash
.venv/bin/pytest -q                                   # tüm testler (ağsız, ~1 dk; CEKCOZ_FAKE=1 conftest'te)
.venv/bin/pytest -q tests/test_engines.py -k slayt    # tek dosya / tek test
CEKCOZ_FAKE=1 .venv/bin/uvicorn server.main:app --port 8140   # yerel API (sahte analiz/render)
CEKCOZ_FAKE=1 .venv/bin/python -m server.worker.main          # yerel worker
```

Dağıtım (canlı: Farabi, `/opt/cekcoz`, servisler `User=cekcoz`):
```bash
sudo rsync -a server/ /opt/cekcoz/server/ && sudo chown -R root:cekcoz /opt/cekcoz/server
sudo systemctl restart cekcoz-api cekcoz-worker
curl -s localhost:8140/api/saglik          # llm ve tts true olmalı
```
Tahta istemcisi: `SSHPASS=... client/kur_tahta.sh <tahta>.local <sunucu_url>` (her tahtada `~/cekcoz-istemci`). Tahtalarda Python 3.11, sunucuda 3.12 (manim tekerlekleri); istemci kodu 3.11 uyumlu kalmalı.

## Mimari

Akış: tahta (`client/tahta_buton.py`, PyQt6) → `POST /api/coz` (kısa kenar <1000 px ise ≤4x LANCZOS büyütme) → `server/api` (FastAPI :8140; ayrıca `GET /api/rapor/haftalik`) işi SQLite WAL kuyruğuna yazar → `server/worker/main.py` (ayrı systemd servisi) `claim_job` ile alır, **her iş için `spawn` ile ayrı süreç** açar (`MAX_WORKERS`, canlıda 2; `JOB_TIMEOUT`'ta öldürür) → `processor.process` aşamaları çalıştırır → MP4 `OUTPUT_DIR/<id>.mp4` → istemci `GET /api/durum` ile 2 sn'de bir yoklar, `GET /api/video` ile indirip `mpv` + `client/adim.lua` ile oynatır.

Aşamalar (`server/worker/processor.py`):
1. **vision** — `server/ai/vision.py`: OpenAI uyumlu uç nokta (CLIProxy :8317), `VISION_MODELS` sırasıyla dener (403/404/429/5xx → sıradaki); `google/` önekli modeller CLIProxy'siz doğrudan Google'a (`GEMINI_API_KEYS`) gider. Son 30 dk'da aynı tahtadan benzer soru (`files.dhash` Hamming ≤ 12, `jobs.gorsel_hash`) 2./3. kez gelirse `vision.model_sirala` daha önce kullanılmamış modelleri öne alır (hem `vision` hem `kalem/plan.py`). Çıktı `server/schemas.py` `Solution` JSON'u. `readable=False` veya `confidence<0.6` → iş `failed`, çözüm uydurulmaz.
2. **dogrulama** — `server/ai/validator.py`: `sympy_check` varsa SymPy ile bağımsız doğrulama; süre sınırı `SIGALRM` ile (iş süreci daemon, çocuk süreç açamaz).
3. **tts** — `server/tts/__init__.py`: Türkçe parçalar önce `okunus.duzelt` ile okunuşa çevrilir (şık/değişken harfi, Roma rakamı, kesir, kısaltma; her kural ölçülmüş hataya dayanır, başlık yorumuna bak). `TTS_ENGINE=ema` (varsayılan; `tts/ema.py`, `TTS_URL`, çağrılar `flock` ile seri) veya `edge` (`tts/edge.py`, Türkçe Edge TTS `tr-TR-AhmetNeural`, MEB CA'lı, cümleler 4 eşzamanlı; hata olursa EMA'ya düşer); sha1 önbellekli. Ses render'dan ÖNCE güvenilir süreçte üretilir. `[en]…[/en]` işaretli parçalar `karisik.py` ile Kokoro'da (CPU, `am_michael`, model dosyaları repo dışında `<DB_PATH klasörü>/modeller/kokoro/`); model yok/hata → işaretler silinip tamamı Türkçe TTS'e gider.
4. **render** — `server/engines/__init__.py`: her ders önce kalem yolunu dener; düşerse Matematik/Fizik/Kimya → `manim_engine` (önce paralel `manim_template.py` şablonu + ortak `data/tex_onbellek`, `solution.json`'u çalışma anında okur; düşerse `codegen.py` LLM kodu + AST beyaz liste + ≤`MAX_RENDER_RETRIES` onarım; o da düşerse slayt), diğer dersler → `slide_engine` (Pillow + ffmpeg). Manim, `sandbox.py` ile temiz ortamlı (API anahtarı yok, rlimit) alt süreçte koşar; sesleri `voice_service.py` (`PrecomputedService`) diskten hash ile alır.
5. **mux** — `server/engines/paralel.py` ve `server/utils/ffmpeg.py`: paralel bölümlerde ses görüntü süresine kadar sessizlikle doldurulur (`apad`), adımlar MP4 CHAPTER olur; `adim.lua` bölümlere göre Önceki/Tekrar/Dur çalışır.

**Kalem yolu** (`server/kalem/`, tüm dersler — branşa özel plan şablonu, `engines.render` önce bunu dener, her hatada şablona/slayta düşer): `server/ai/__init__.analyze` başında `kalem.baslat` kalem planını (`plan.py`, ayrı vision çağrısı; geçersiz/küçük `soru_kutusu` tüm görsele düşer) ve Tesseract kelime kutularını (`satirlar.py`) daemon iş parçacıklarında ister. `motor.render_kalem`: plan → `dogrula.py` (kâğıt satırlarındaki eşitlikler LLM'siz hesaplanır; iki bağımsız çözümün cevabı karşılaştırılır) → kutu hizalama (metin/etiket eşleşmesi, satır bölme, eksik şık konumu) → `kutulari_ayikla` → plan kaydı (`.plan.json`) → ses → `sahne.py` her bölüm ayrı süreçte (`PARCA=k`; önceki bölümler animasyonsuz kurulur, sabit tohumlu titreme aynı sırayla tüketildiği için birebir aynı) paralel render → `paralel.birlestir` + bölümler. Sahne değişikliğinde bölüm geçişlerinin dikişsiz kaldığını kontrol et (son kare = sonraki ilk kare). Font `server/kalem/fonts/Caveat.ttf` (OFL), sandbox'ta `register_font` ile yüklenir.

Ölçüm: `server/utils/zaman.py` `RAPOR` (iş başına ayrı süreç olduğu için modül düzeyi global). Her iş `job <id8> aşama=<vision|dogrulama|tts|render|mux|toplam> süre=..` satırı basar; hata `job <id8> HATA aşama=..`. Süreler meta_json `sureler`'de. Canlı log: `/var/lib/cekcoz/logs/worker.log` (root ile okunur).

Saklama (`server/utils/files.py` `cleanup_old`, worker'da saatte bir): 👍 ve 👎 süresiz (👎 inceleme için), işaretsiz `RETENTION_DAYS`; `TEMP_DIR/uploads` hiç silinmez.

## Kurallar ve tuzaklar

- Ollama kullanılmaz (kalıcı karar); LLM yalnız CLIProxy üzerinden.
- `config.py` `get_settings()` `lru_cache`'li; testler env değiştirince `cache_clear()` gerekir (conftest yapıyor). Testler gerçek `.env`'i okumasın diye `CEKCOZ_ENV_FILE` sahte yola ayarlanır.
- Manim videosu 1280x720, slayt 1920x1080; `validate_mp4` yalnız bu ikisini kabul eder.
- Uzak komutta `pgrep -f tahta_buton.py` ssh kabuğunu da bulur; kurulum betiği adı değişkenle kurar (`B=tahta; ${B}_buton.py`).
- Mimari kararlar ve gerekçeleri `DECISIONS.md`'de; yeni kararı oraya `## tarih - başlık` + Ne yapıldı/Neden biçiminde ekle.
- Okul kurulumunun altyapı kaydı repo dışında (llm-cluster-wiki), buraya kopyalanmaz.
