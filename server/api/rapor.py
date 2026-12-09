"""Haftalık rapor: öğretmen geri bildirimleri (👍/👎), ders/tahta/çözüm yolu dağılımı, 8 haftalık eğilim.
Haftalar Türkiye saatine göre pazartesi 00:00 – pazar 24:00 (ISO hafta, ör. 2026-W50)."""
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException

from server import database as db
from server.api.jobs import require_token

router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
TR = ZoneInfo("Europe/Istanbul")
EGILIM_HAFTA = 8


def _hafta_coz(hafta: str | None, bugun: date) -> date:
    """'2026-W50' -> o haftanın pazartesisi; boşsa bu hafta."""
    if not hafta:
        return bugun - timedelta(days=bugun.weekday())
    m = re.fullmatch(r"(\d{4})-W(\d{1,2})", hafta)
    if not m:
        raise HTTPException(422, "hafta biçimi YYYY-Www olmalı (ör. 2026-W50)")
    try:
        return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
    except ValueError as e:
        raise HTTPException(422, f"geçersiz hafta: {e}") from e


def _ad(pazartesi: date) -> str:
    y, w, _ = pazartesi.isocalendar()
    return f"{y}-W{w:02d}"


def _utc_iso(gun: date) -> str:
    return datetime.combine(gun, time.min, TR).astimezone(timezone.utc).isoformat()


def _meta(r: dict) -> dict:
    try:
        return json.loads(r.get("meta_json") or "{}")
    except ValueError:
        return {}


def _oran(begen: int, begenme: int) -> float | None:
    return round(begen / (begen + begenme), 3) if begen + begenme else None


def _grupla(isler: list[dict], anahtar) -> list[dict]:
    g: dict = defaultdict(lambda: {"soru": 0, "begen": 0, "begenme": 0, "sureler": []})
    for r in isler:
        k = anahtar(r) or "—"
        g[k]["soru"] += 1
        if r["geri_bildirim"] in ("begen", "begenme"):
            g[k][r["geri_bildirim"]] += 1
        sure = r["_meta"].get("generation_sec")
        if r["status"] == "completed" and isinstance(sure, (int, float)):
            g[k]["sureler"].append(sure)
    sonuc = []
    for ad, v in g.items():
        s = v.pop("sureler")
        sonuc.append({"ad": ad, **v, "begeni_orani": _oran(v["begen"], v["begenme"]),
                      "ort_sure": round(sum(s) / len(s), 1) if s else None})
    return sorted(sonuc, key=lambda x: (-x["soru"], x["ad"]))


def deneme_mi(r: dict) -> bool:
    """Tahta kimliksiz (elle/curl) ya da adında "test" geçen istekler geliştirme denemesidir; rapora girmez."""
    return not r["tahta_id"] or "test" in r["tahta_id"].lower()


def rapor_olustur(isler: list[dict], pazartesi: date) -> dict:
    """Saf hesap (DB'siz, test edilebilir). isler: seçili hafta + önceki 7 haftanın işleri."""
    bas = datetime.combine(pazartesi, time.min, TR)
    for r in isler:
        r["_meta"] = _meta(r)
        r["_yerel"] = datetime.fromisoformat(r["created_at"]).astimezone(TR)
    deneme = sum(deneme_mi(r) for r in isler if bas <= r["_yerel"] < bas + timedelta(days=7))
    isler = [r for r in isler if not deneme_mi(r)]
    hafta = [r for r in isler if bas <= r["_yerel"] < bas + timedelta(days=7)]
    tamam = [r for r in hafta if r["status"] == "completed"]
    begen = sum(r["geri_bildirim"] == "begen" for r in hafta)
    begenme = sum(r["geri_bildirim"] == "begenme" for r in hafta)
    sureler = [r["_meta"]["generation_sec"] for r in tamam
               if isinstance(r["_meta"].get("generation_sec"), (int, float))]
    egilim = []
    for i in range(EGILIM_HAFTA - 1, -1, -1):
        p = pazartesi - timedelta(weeks=i)
        b = datetime.combine(p, time.min, TR)
        h = [r for r in isler if b <= r["_yerel"] < b + timedelta(days=7)]
        egilim.append({"hafta": _ad(p), "baslangic": p.isoformat(), "soru": len(h),
                       "begen": sum(r["geri_bildirim"] == "begen" for r in h),
                       "begenme": sum(r["geri_bildirim"] == "begenme" for r in h)})
    begenmeler = [{
        "job_id": r["id"], "zaman": r["_yerel"].isoformat(timespec="minutes"), "tahta": r["tahta_id"],
        "ders": r["subject"] or r["_meta"].get("subject"), "konu": r["_meta"].get("topic"),
        "cevap": r["_meta"].get("final_answer"), "model": r["_meta"].get("model"),
        "yol": r["_meta"].get("render_yolu"), "dogrulandi": r["_meta"].get("verified"),
        "not": r["geri_bildirim_notu"],
        "soru_url": f"/api/is/{r['id']}/soru" if r["image_path"] and Path(r["image_path"]).is_file() else None,
        "video_url": f"/api/video/{r['id']}" if r.get("video_path") and Path(r["video_path"]).is_file() else None,
    } for r in hafta if r["geri_bildirim"] == "begenme"]
    hatalar = Counter(r["message"] for r in hafta if r["status"] == "failed")
    return {
        "hafta": _ad(pazartesi), "baslangic": pazartesi.isoformat(),
        "bitis": (pazartesi + timedelta(days=6)).isoformat(),
        "onceki": _ad(pazartesi - timedelta(weeks=1)), "sonraki": _ad(pazartesi + timedelta(weeks=1)),
        "toplam": {
            "soru": len(hafta), "tamamlanan": len(tamam),
            "basarisiz": sum(r["status"] == "failed" for r in hafta),
            "begen": begen, "begenme": begenme, "geri_bildirimsiz": len(tamam) - sum(
                r["geri_bildirim"] in ("begen", "begenme") for r in tamam),
            "begeni_orani": _oran(begen, begenme),
            "dogrulanan": sum(bool(r["_meta"].get("verified")) for r in tamam),
            "ort_sure": round(sum(sureler) / len(sureler), 1) if sureler else None,
        },
        "dersler": _grupla(hafta, lambda r: r["subject"] or r["_meta"].get("subject")),
        "tahtalar": _grupla(hafta, lambda r: r["tahta_id"]),
        "yollar": _grupla(tamam, lambda r: r["_meta"].get("render_yolu")),
        "hata_nedenleri": [{"mesaj": m, "sayi": n} for m, n in hatalar.most_common()],
        "deneme_haric": deneme,
        "begenmeler": begenmeler,
        "egilim": egilim,
    }


@router.get("/rapor/haftalik")
def haftalik(hafta: str | None = None):
    pazartesi = _hafta_coz(hafta, datetime.now(TR).date())
    ilk = pazartesi - timedelta(weeks=EGILIM_HAFTA - 1)
    isler = db.list_between(_utc_iso(ilk), _utc_iso(pazartesi + timedelta(days=7)))
    return rapor_olustur(isler, pazartesi)
