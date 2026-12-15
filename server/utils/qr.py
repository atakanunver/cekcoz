"""Saf Python ISO/IEC 18004 QR kod üreteci (harici paket yok; Byte kipi, ECC-L, sürüm 1..10).

Döndürülen matris sessiz bölge (quiet zone) olmadan salt NxN modül listesidir ("1": koyu, "0": açık);
çizen katman (istemci/web) kendi beyaz kenar boşluğunu (en az 4 modül) ekler.
"""
from __future__ import annotations

# Sürüm -> (blok_basi_ec, ((blok_sayisi, blok_basi_veri), ...), hizalama_merkezleri, artik_bit)
_SURUMLER_L: dict[int, tuple[int, tuple[tuple[int, int], ...], tuple[int, ...], int]] = {
    1: (7, ((1, 19),), (), 0),
    2: (10, ((1, 34),), (6, 18), 7),
    3: (15, ((1, 55),), (6, 22), 7),
    4: (20, ((1, 80),), (6, 26), 7),
    5: (26, ((1, 108),), (6, 30), 7),
    6: (18, ((2, 68),), (6, 34), 7),
    7: (20, ((2, 78),), (6, 22, 38), 0),
    8: (24, ((2, 97),), (6, 24, 42), 0),
    9: (30, ((2, 116),), (6, 26, 46), 0),
    10: (18, ((2, 68), (2, 69)), (6, 28, 50), 0),
}

# GF(256) ilkel polinomu: x^8 + x^4 + x^3 + x^2 + 1 (0x11D)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _init_gf() -> None:
    x = 1
    for i in range(255):
        _GF_EXP[i] = x
        _GF_LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]


_init_gf()


def _gf_mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_gen(derece: int) -> list[int]:
    gen = [1]
    for i in range(derece):
        nxt = [0] * (len(gen) + 1)
        alpha = _GF_EXP[i]
        for j, c in enumerate(gen):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, alpha)
        gen = nxt
    return gen


def _rs_ec(veri: list[int], ec_sayisi: int) -> list[int]:
    gen = _rs_gen(ec_sayisi)
    rem = list(veri) + [0] * ec_sayisi
    for i in range(len(veri)):
        k = rem[i]
        if k:
            for j in range(1, ec_sayisi + 1):
                rem[i + j] ^= _gf_mul(gen[j], k)
    return rem[len(veri):]


def _surum_sec(bayt_sayisi: int) -> int:
    for v, (_, bloklar, _, _) in _SURUMLER_L.items():
        veri_cw = sum(n * d for n, d in bloklar)
        uzunluk_biti = 8 if v <= 9 else 16
        kapasite = (veri_cw * 8 - 4 - uzunluk_biti) // 8
        if bayt_sayisi <= kapasite:
            return v
    raise ValueError(f"QR metni çok uzun ({bayt_sayisi} bayt; en fazla 271 bayt desteklenir)")


def _veri_kodla(ham: bytes, surum: int) -> list[int]:
    ec_sayisi, bloklar, _, artik = _SURUMLER_L[surum]
    toplam_veri_cw = sum(n * d for n, d in bloklar)
    toplam_bit = toplam_veri_cw * 8
    uzunluk_biti = 8 if surum <= 9 else 16

    bitler: list[int] = []

    def ekle(deger: int, adet: int) -> None:
        for i in range(adet - 1, -1, -1):
            bitler.append((deger >> i) & 1)

    ekle(0b0100, 4)  # Byte kipi
    ekle(len(ham), uzunluk_biti)
    for b in ham:
        ekle(b, 8)
    # Sonlandırıcı (en çok 4 sıfır biti) + bayt hizalaması
    ekle(0, min(4, toplam_bit - len(bitler)))
    if len(bitler) % 8:
        ekle(0, 8 - (len(bitler) % 8))

    cw = [int("".join(str(b) for b in bitler[i:i + 8]), 2) for i in range(0, len(bitler), 8)]
    dolgu = (0xEC, 0x11)
    idx = 0
    while len(cw) < toplam_veri_cw:
        cw.append(dolgu[idx & 1])
        idx += 1

    # Bloklara ayır, her blok için Reed-Solomon EC üret, sonra serpiştir
    veri_bloklari: list[list[int]] = []
    ec_bloklari: list[list[int]] = []
    pos = 0
    for adet, uzunluk in bloklar:
        for _ in range(adet):
            parca = cw[pos:pos + uzunluk]
            pos += uzunluk
            veri_bloklari.append(parca)
            ec_bloklari.append(_rs_ec(parca, ec_sayisi))

    serpili: list[int] = []
    en_uzun = max(len(b) for b in veri_bloklari)
    for i in range(en_uzun):
        for b in veri_bloklari:
            if i < len(b):
                serpili.append(b[i])
    for i in range(ec_sayisi):
        for e in ec_bloklari:
            serpili.append(e[i])

    cikti: list[int] = []
    for byte in serpili:
        for i in range(7, -1, -1):
            cikti.append((byte >> i) & 1)
    cikti.extend([0] * artik)
    return cikti


def _bch_bicim(maske: int) -> int:
    # ECC-L = 0b01; BCH(15, 5) üreteci = 0x537, maske = 0x5412
    veri = (0b01 << 3) | maske
    rem = veri << 10
    for i in range(4, -1, -1):
        if (rem >> (i + 10)) & 1:
            rem ^= 0x537 << i
    return ((veri << 10) | rem) ^ 0x5412


def _bch_surum(surum: int) -> int:
    # BCH(18, 6) üreteci = 0x1F25
    rem = surum << 12
    for i in range(5, -1, -1):
        if (rem >> (i + 12)) & 1:
            rem ^= 0x1F25 << i
    return (surum << 12) | rem


def _bicim_yaz(izgara: list[list[int]], maske: int) -> None:
    n = len(izgara)
    bits = _bch_bicim(maske)
    kopya1 = (
        [(8, c) for c in range(6)]
        + [(8, 7), (8, 8), (7, 8)]
        + [(r, 8) for r in range(5, -1, -1)]
    )
    kopya2 = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for i in range(15):
        val = (bits >> (14 - i)) & 1
        r1, c1 = kopya1[i]
        r2, c2 = kopya2[i]
        izgara[r1][c1] = val
        izgara[r2][c2] = val


def _sablon_kur(surum: int) -> tuple[list[list[int]], list[list[bool]]]:
    n = 17 + 4 * surum
    izgara = [[0] * n for _ in range(n)]
    islev = [[False] * n for _ in range(n)]

    # 3 bulucu desen + ayırıcılar
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    koyu = 0 <= dr <= 6 and 0 <= dc <= 6 and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    izgara[r][c] = 1 if koyu else 0
                    islev[r][c] = True

    # Zamanlama desenleri
    for i in range(8, n - 8):
        v = 1 if i % 2 == 0 else 0
        izgara[6][i] = v
        islev[6][i] = True
        izgara[i][6] = v
        islev[i][6] = True

    # Sabit koyu modül
    izgara[4 * surum + 9][8] = 1
    islev[4 * surum + 9][8] = True

    # Hizalama desenleri
    merkezler = _SURUMLER_L[surum][2]
    for r0 in merkezler:
        for c0 in merkezler:
            if (r0 < 9 and c0 < 9) or (r0 < 9 and c0 > n - 9) or (r0 > n - 9 and c0 < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    izgara[r0 + dr][c0 + dc] = 0 if max(abs(dr), abs(dc)) == 1 else 1
                    islev[r0 + dr][c0 + dc] = True

    # Biçim bilgisi konumlarını ayır
    for i in range(9):
        islev[8][i] = True
        islev[i][8] = True
    for i in range(8):
        islev[8][n - 1 - i] = True
    for i in range(7):
        islev[n - 1 - i][8] = True

    # Sürüm bilgisi (sürüm >= 7)
    if surum >= 7:
        vbits = _bch_surum(surum)
        for i in range(18):
            val = (vbits >> i) & 1
            r, c = n - 11 + (i % 3), i // 3
            izgara[r][c] = val
            islev[r][c] = True
            izgara[c][r] = val
            islev[c][r] = True

    return izgara, islev


def _veri_yerlestir(izgara: list[list[int]], islev: list[list[bool]], bitler: list[int]) -> None:
    n = len(izgara)
    idx = 0
    c = n - 1
    yukari = True
    while c > 0:
        if c == 6:
            c -= 1
        satirlar = range(n - 1, -1, -1) if yukari else range(n)
        for r in satirlar:
            for dc in (0, -1):
                cc = c + dc
                if not islev[r][cc]:
                    izgara[r][cc] = bitler[idx] if idx < len(bitler) else 0
                    idx += 1
        c -= 2
        yukari = not yukari


_MASKELER = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
)
_N3_A = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
_N3_B = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)


def _ceza(izgara: list[list[int]]) -> int:
    n = len(izgara)
    puan = 0

    def cizgi_cezasi(dizi: list[int]) -> int:
        p = 0
        renk, say = dizi[0], 1
        for x in dizi[1:]:
            if x == renk:
                say += 1
            else:
                if say >= 5:
                    p += 3 + (say - 5)
                renk, say = x, 1
        if say >= 5:
            p += 3 + (say - 5)
        for i in range(n - 10):
            pencere = tuple(dizi[i:i + 11])
            if pencere == _N3_A or pencere == _N3_B:
                p += 40
        return p

    for r in range(n):
        puan += cizgi_cezasi(izgara[r])
    for c in range(n):
        puan += cizgi_cezasi([izgara[r][c] for r in range(n)])
    for r in range(n - 1):
        row, nxt = izgara[r], izgara[r + 1]
        for c in range(n - 1):
            if row[c] == row[c + 1] == nxt[c] == nxt[c + 1]:
                puan += 3
    koyu = sum(sum(row) for row in izgara)
    puan += int(abs(koyu * 100.0 / (n * n) - 50.0) // 5) * 10
    return puan


def qr_matris(metin: str) -> list[str]:
    """Metni ISO/IEC 18004 QR koduna çevirir; sessiz bölgesiz NxN '0'/'1' satır listesi döner."""
    ham = metin.encode("utf-8")
    surum = _surum_sec(len(ham))
    bitler = _veri_kodla(ham, surum)
    temel, islev = _sablon_kur(surum)
    _veri_yerlestir(temel, islev, bitler)

    n = len(temel)
    en_iyi: list[list[int]] | None = None
    en_dusuk = 10**9
    for m, fn in enumerate(_MASKELER):
        aday = [
            [temel[r][c] ^ (1 if (not islev[r][c] and fn(r, c)) else 0) for c in range(n)]
            for r in range(n)
        ]
        _bicim_yaz(aday, m)
        p = _ceza(aday)
        if p < en_dusuk:
            en_dusuk = p
            en_iyi = aday

    assert en_iyi is not None
    return ["".join("1" if v else "0" for v in row) for row in en_iyi]
