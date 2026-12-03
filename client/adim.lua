-- Adım adım mod: video kendi akar; alt bantta etiket + dokunmatik butonlar HEP görünür. mpv 0.35 Lua (5.2: "//" yok).
local ov = mp.create_osd_overlay("ass-events")
local mode = "oynat"      -- "oynat" | "son" (video sonu, keep-open)
local gecici = nil        -- kısa süreli bant mesajı (Bildirildi...)
local gecici_zaman = nil
local tepki = nil         -- nil | "begen" | "begenme" (seçili vurgulu kalır)
local gonderiliyor = false
local buton = {}
local BANT = 150

local function bolumler() return mp.get_property_native("chapter-list") or {} end
local function bolum() return math.max(mp.get_property_number("chapter") or 0, 0) end

local function kutu(x, y, w, h, renk, kenar)
    return string.format("{\\an7\\pos(%d,%d)\\bord3\\3c&H%s&\\1c&H%s&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}", x, y, kenar or "FFFFFF", renk, w, w, h, h)
end

-- Başparmak (ASS vektör, emoji yok): 100x100 birimlik şekil, s px'e ölçeklenir; asagi=true dikey çevirir.
local BASPARMAK = { { 33, 46 }, { 48, 14 }, { 54, 8 }, { 62, 10 }, { 66, 18 }, { 58, 38 }, { 86, 38 }, { 93, 46 },
                    { 91, 56 }, { 86, 82 }, { 80, 90 }, { 33, 90 } }
local MANSET = { { 6, 44 }, { 26, 44 }, { 26, 90 }, { 6, 90 } }

local function cizgi(pts, s, asagi)
    local t = {}
    for i, p in ipairs(pts) do
        local x, y = p[1] * s / 100, (asagi and 100 - p[2] or p[2]) * s / 100
        t[#t + 1] = string.format("%s %d %d", i == 1 and "m" or "l", math.floor(x + 0.5), math.floor(y + 0.5))
    end
    return table.concat(t, " ")
end

local function basparmak(x, y, s, asagi)
    x, y = math.floor(x), math.floor(y)
    local on = string.format("{\\an7\\pos(%d,%d)\\bord0\\1c&HFFFFFF&\\p1}", x, y)
    return on .. cizgi(BASPARMAK, s, asagi) .. "{\\p0}\n" .. on .. cizgi(MANSET, s, asagi) .. "{\\p0}"
end

local function yaz(cx, cy, size, metin)
    return string.format("{\\an5\\pos(%.0f,%.0f)\\fs%d\\b1\\bord0\\1c&HFFFFFF&}%s", cx, cy, size, metin)
end

local function toplam()
    local bl = bolumler()
    local n = #bl
    if n > 0 and bl[n].title == "Cevap" then n = n - 1 end
    return n
end

local function etiket_yap(c, tamam)
    local bl = bolumler()
    local b = bl[c + 1]
    if not b then return "" end
    if b.title == "Cevap" then return "Cevap" end
    return string.format(tamam and "Adım %d/%d tamamlandı — %s" or "Adım %d/%d — %s", c + 1, toplam(), b.title or "")
end

local function ciz()
    local w = mp.get_property_number("osd-width") or 1280
    local h = mp.get_property_number("osd-height") or 720
    ov.res_x, ov.res_y = w, h
    local ev = {}
    buton = {}
    ev[#ev + 1] = string.format("{\\an7\\pos(0,%d)\\bord0\\1c&H000000&\\1a&H40&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}", h - BANT, w, w, BANT, BANT)
    local metin = gecici or etiket_yap(bolum(), mode == "son")
    if metin ~= "" then
        ev[#ev + 1] = string.format("{\\an8\\pos(%d,%d)\\fs24\\b1\\bord2\\3c&H000000&\\1c&HFFFFFF&}%s", math.floor(w / 2), h - BANT + 12, metin)
    end
    local begen = { "Beğen", "adim-begen", tepki == "begen" and "327D2E" or "645A45", "begen" }
    local begenme = { "Beğenme", "adim-begenme", tepki == "begenme" and "2828C6" or "645A45", "begenme" }
    local liste
    if mode == "son" then
        liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Baştan", "adim-bastan", "7A3A1F" },
                  begen, begenme, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
    else
        local dd = mp.get_property_bool("pause") and { "▶ Devam", "adim-durdevam", "3A7A1F" } or { "⏸ Dur", "adim-durdevam", "3A7A1F" }
        liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Tekrar", "adim-tekrar", "7A3A1F" },
                  dd, begen, begenme, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
    end
    local gap = 14
    local bw = math.min(270, math.floor((w - (#liste + 1) * gap) / #liste))
    local bh = 80
    local fs = bw < 270 and 26 or 32
    local x0 = math.floor((w - (#liste * bw + (#liste - 1) * gap)) / 2)
    local y = h - bh - 20
    for i, b in ipairs(liste) do
        local x = x0 + (i - 1) * (bw + gap)
        buton[i] = { x = x, y = y, w = bw, h = bh, ad = b[2] }
        local secili = b[4] and tepki == b[4]
        ev[#ev + 1] = kutu(x, y, bw, bh, b[3], secili and "00D7FF" or nil)
        if b[4] then
            local ik = 40
            ev[#ev + 1] = basparmak(x + 14, y + (bh - ik) / 2, ik, b[4] == "begenme")
            ev[#ev + 1] = yaz(x + 14 + ik + (bw - 14 - ik) / 2, y + bh / 2, fs, b[1])
        else
            ev[#ev + 1] = yaz(x + bw / 2, y + bh / 2, fs, b[1])
        end
    end
    ov.data = table.concat(ev, "\n")
    ov:update()
end

local function mesaj(metin, sn)
    gecici = metin
    if gecici_zaman then gecici_zaman:kill() end
    gecici_zaman = mp.add_timeout(sn, function() gecici = nil; ciz() end)
    ciz()
end

local function git(b)
    if #bolumler() > 0 then
        mp.set_property_number("chapter", b)
    else
        mp.commandv("seek", "0", "absolute")
    end
    mp.set_property_bool("pause", false)
end

local function onceki() git(math.max(bolum() - 1, 0)) end
local function tekrar() git(bolum()) end
local function bastan() git(0) end
local function durdevam()
    if mode ~= "oynat" then return end
    mp.set_property_bool("pause", not mp.get_property_bool("pause"))
end
local function kapat() mp.command("quit") end

local function is_id()
    local j = mp.get_opt("adim-job")
    if j and j ~= "" then return j end
    local ad = (mp.get_property("filename") or ""):gsub("%.mp4$", "")
    return ad
end

local function tepki_bildir(tur)
    if gonderiliyor or tepki == tur then return end
    local py, betik = mp.get_opt("adim-python"), mp.get_opt("adim-betik")
    if not py or not betik or py == "" or betik == "" then return mesaj("Gönderilemedi", 3) end
    local onceki = tepki
    tepki = tur
    gonderiliyor = true
    ciz()
    mp.command_native_async({ name = "subprocess", args = { py, betik, is_id(), tur }, playback_only = false }, function(ok, res)
        gonderiliyor = false
        if ok and res and res.status == 0 then
            mesaj("Kaydedildi, teşekkürler", 3)
        else
            tepki = onceki
            mesaj("Gönderilemedi", 3)
        end
    end)
end
local function begen() tepki_bildir("begen") end
local function begenme() tepki_bildir("begenme") end

local islem = { ["adim-onceki"] = onceki, ["adim-tekrar"] = tekrar, ["adim-durdevam"] = durdevam, ["adim-bastan"] = bastan,
                ["adim-kapat"] = kapat, ["adim-begen"] = begen, ["adim-begenme"] = begenme }
for ad, f in pairs(islem) do mp.register_script_message(ad, f) end

mp.observe_property("chapter", "number", function() ciz() end)
mp.observe_property("pause", "bool", function() ciz() end)
mp.observe_property("osd-width", "number", function() ciz() end)
mp.observe_property("osd-height", "number", function() ciz() end)

mp.observe_property("eof-reached", "bool", function(_, e)
    if e then
        if #bolumler() == 0 then return mp.command("quit") end
        mode = "son"
    else
        mode = "oynat"
    end
    ciz()
end)

local function tik()
    local mx, my = mp.get_mouse_pos()
    for _, b in ipairs(buton) do
        if mx >= b.x and mx <= b.x + b.w and my >= b.y and my <= b.y + b.h then return islem[b.ad]() end
    end
    durdevam()
end

mp.add_forced_key_binding("MBTN_LEFT", "adim-tik", tik)
mp.add_forced_key_binding("MBTN_LEFT_DBL", "adim-tik2", tik)
ciz()
