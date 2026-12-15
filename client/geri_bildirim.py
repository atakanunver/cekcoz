"""mpv Lua'dan çağrılır: python geri_bildirim.py <job_id> [tur|durum]. Çıkış kodu 0=başarılı, 1=hata."""
import json
import logging
import sys
from pathlib import Path

import api_client as ac
import durum as dm

log = logging.getLogger("cekcoz")


def calistir(job_id, tur="yanlis", ayar=None, api=None):
    if api is None:
        ayar = ayar or dm.ayar_yukle()
        api = ac.Api(ayar["sunucu"], ayar["token"])
    if tur == "durum":
        veri = api.yayin_bilgi(job_id)
        if not veri or veri.get("ok") is False:
            return 1
        cikti = {
            "ok": True,
            "tur": "begen",
            "yayin_url": veri.get("yayin_url"),
            "qr": veri.get("qr"),
        }
        print(json.dumps(cikti, ensure_ascii=False))
        return 0
    try:
        yanit = api.geri_bildirim(job_id, tur)
    except ac.ApiHata as e:
        log.warning("iş %s aşama=geri_bildirim hata=%s", job_id[:8], e.mesaj)
        return 1
    if isinstance(yanit, dict):
        print(json.dumps(yanit, ensure_ascii=False))
    log.info("iş %s aşama=geri_bildirim tür=%s gönderildi", job_id[:8], tur)
    return 0


def main(argv):
    if len(argv) < 2:
        return 2
    cache = Path.home() / ".cache" / "cekcoz"
    cache.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=cache / "istemci.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        return calistir(argv[1], argv[2] if len(argv) > 2 else "yanlis")
    except Exception:
        log.exception("iş %s aşama=geri_bildirim beklenmeyen hata", argv[1][:8])
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
