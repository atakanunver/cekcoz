"""Okunuş düzeltici: EMA'nın bozuk okuduğu biçimler (ölçüm: EMA sesi Whisper STT ile dinlendi, 2026-12-09)."""
import pytest

from server.tts import okunus


@pytest.mark.parametrize("girdi,beklenen", [
    ("Doğru cevap A şıkkı.", "Doğru cevap, a şıkkı."),          # ünlü harf: önüne virgül
    ("Doğru cevap B şıkkı.", "Doğru cevap bee şıkkı."),          # ünsüz: ünlüsü ikilenmiş ad
    ("B ile C elendi.", "bee ile cee elendi."),
    ("O hâlde cevap D olur. O zaman bitti.", "o hâlde cevap dee olur. o zaman bitti."),  # noktadan sonra virgül yok
    ("C) Yalnız III", "cee Yalnız üç"),
    ("Yalnız III doğrudur.", "Yalnız üç doğrudur."),
    ("I ve II yanlıştır.", "bir ve iki yanlıştır."),
    ("I. öncül doğrudur.", "birinci öncül doğrudur."),
    ("XV. yüzyılda Osmanlı.", "on beşinci yüzyılda Osmanlı."),
    ("Cevap 3/4 olur.", "Cevap dörtte üç olur."),
    ("Cevap 5/6 olur.", "Cevap altıda beş olur."),
    ("12/05/2026 tarihinde.", "12/05/2026 tarihinde."),            # tarih kesir değil
    ("2·24 = 48", "2 çarpı 24 = 48"),
    ("Alan 36 cm² olur.", "Alan 36 santimetrekare olur."),
    ("TBMM açıldı.", "tee bee mee mee açıldı."),
    ("MÖ 220 yılında.", "milattan önce 220 yılında."),
    ("X ışını", "iks ışını"),
    ("Kelime içindeki büyük harfler dokunulmaz: Ankara, ABCDEF.", "Kelime içindeki büyük harfler dokunulmaz: Ankara, ABCDEF."),
    ("x'in katsayısı a eksi 2b", "iks'in katsayısı a eksi 2b"),
    ("f(b) değeri f b ve (x) için", "ef(be) değeri ef be ve (iks) için"),
    ("Yol 5 m, süre 3 s; ve o gelir.", "Yol 5 m, süre 3 s; ve o gelir."),
])
def test_duzelt(girdi, beklenen):
    assert okunus.duzelt(girdi) == beklenen


def test_sayi_ve_sira_yazi():
    assert [okunus.sayi_yazi(n) for n in (0, 7, 15, 100, 1071, 2026)] == [
        "sıfır", "yedi", "on beş", "yüz", "bin yetmiş bir", "iki bin yirmi altı"]
    assert [okunus.sira_yazi(n) for n in (1, 4, 9, 15, 20, 40)] == [
        "birinci", "dördüncü", "dokuzuncu", "on beşinci", "yirminci", "kırkıncı"]
    assert [okunus.bulunma(w) for w in ("dört", "iki", "altı", "üç", "beş")] == ["dörtte", "ikide", "altıda", "üçte", "beşte"]


def test_synthesize_turkce_parcayi_duzeltir(env, monkeypatch, tmp_path):
    from server import tts
    gonderilen = []

    class Sahte:
        def synthesize(self, t):
            gonderilen.append(t)
            return tmp_path / "x.wav"
    monkeypatch.setattr(tts, "get_tts", lambda: Sahte())
    tts.synthesize("Doğru cevap B şıkkı.")
    assert gonderilen == ["Doğru cevap bee şıkkı."]
