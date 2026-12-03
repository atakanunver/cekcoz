-- Adım adım mod: bölüm bitmeden hemen önce durur, dokunmatik butonlar gösterir. mpv 0.35 Lua (5.2: "//" yok).
local ov = mp.create_osd_overlay("ass-events")
local mode = nil          -- nil: gizli | "adim" | "son"
local onceki_h, tekrar_h = 0, 0
local etiket = nil        -- duraklamada gösterilen etiket
local skip = nil          -- Devam ile geçilen bölüm: tekrar durma
local guard = false       -- kendi seek'imiz sürerken durma tetikleme
local buton = {}
local MARJ = 0.15

local function bolumler() return mp.get_property_native("chapter-list") or {} end
local function bolum() return math.max(mp.get_property_number("chapter") or 0, 0) end

local function kutu(x, y, w, h, renk)
    return string.format("{\\an7\\pos(%d,%d)\\bord3\\3c&HFFFFFF&\\1c&H%s&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}", x, y, renk, w, w, h, h)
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
    if not b then return nil end
    if b.title == "Cevap" then return "Cevap" end
    return string.format(tamam and "Adım %d/%d tamamlandı — %s" or "Adım %d/%d — %s", c + 1, toplam(), b.title or "")
end

local function ciz()
    local w = mp.get_property_number("osd-width") or 1280
    local h = mp.get_property_number("osd-height") or 720
    ov.res_x, ov.res_y = w, h
    local ev = {}
    buton = {}
    if mode then
        local bant = 150
        ev[#ev + 1] = string.format("{\\an7\\pos(0,%d)\\bord0\\1c&H000000&\\1a&H40&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}", h - bant, w, w, bant, bant)
        if etiket then
            ev[#ev + 1] = string.format("{\\an8\\pos(%d,%d)\\fs24\\b1\\bord2\\3c&H000000&\\1c&HFFFFFF&}%s", math.floor(w / 2), h - bant + 12, etiket)
        end
        local liste
        if mode == "son" then
            liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Baştan", "adim-bastan", "7A3A1F" }, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
        else
            liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Tekrar", "adim-tekrar", "7A3A1F" },
                      { "▶ Devam", "adim-devam", "3A7A1F" }, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
        end
        local bw, bh, gap = 270, 80, 20
        local x0 = math.floor((w - (#liste * bw + (#liste - 1) * gap)) / 2)
        local y = h - bh - 20
        for i, b in ipairs(liste) do
            local x = x0 + (i - 1) * (bw + gap)
            buton[i] = { x = x, y = y, w = bw, h = bh, ad = b[2] }
            ev[#ev + 1] = kutu(x, y, bw, bh, b[3])
            ev[#ev + 1] = yaz(x + bw / 2, y + bh / 2, 32, b[1])
        end
    end
    ov.data = table.concat(ev, "\n")
    ov:update()
end

local function goster(m, prev, tekrar, metin)
    mode, onceki_h, tekrar_h, etiket = m, prev, tekrar, metin
    mp.set_property_bool("pause", true)
    ciz()
end

local function gizle() mode = nil; ciz() end

local function git(b)
    guard, skip = true, nil
    if #bolumler() > 0 then
        mp.set_property_number("chapter", b)
    else
        mp.commandv("seek", "0", "absolute")
    end
    gizle()
    mp.set_property_bool("pause", false)
end

local function onceki() if mode then git(onceki_h) end end
local function tekrar() if mode == "adim" then git(tekrar_h) end end
local function bastan() if mode then git(0) end end
local function devam()
    if mode ~= "adim" then return end
    skip = bolum()
    gizle()
    mp.set_property_bool("pause", false)
end
local function kapat() mp.command("quit") end

local islem = { ["adim-onceki"] = onceki, ["adim-tekrar"] = tekrar, ["adim-devam"] = devam, ["adim-bastan"] = bastan, ["adim-kapat"] = kapat }
for ad, f in pairs(islem) do mp.register_script_message(ad, f) end

mp.register_event("playback-restart", function()
    if guard then mp.add_timeout(0.3, function() guard = false end) end
end)

-- sıradaki bölümün başlangıcına MARJ kala dur: biten adımın son karesi ekranda kalır
mp.observe_property("time-pos", "number", function(_, t)
    if not t or mode or guard or mp.get_property_bool("pause") then return end
    local bl, c = bolumler(), bolum()
    local sonraki = bl[c + 2]
    if sonraki and c ~= skip and t >= sonraki.time - MARJ then
        goster("adim", math.max(c - 1, 0), c, etiket_yap(c, true))
    end
end)

mp.observe_property("eof-reached", "bool", function(_, e)
    if not e then return end
    if #bolumler() == 0 then return mp.command("quit") end
    local c = bolum()
    goster("son", math.max(c - 1, 0), c, etiket_yap(c, false))
end)

local function tik()
    if not mode then
        local c = bolum()
        return goster("adim", math.max(c - 1, 0), c, etiket_yap(c, false))
    end
    local mx, my = mp.get_mouse_pos()
    for _, b in ipairs(buton) do
        if mx >= b.x and mx <= b.x + b.w and my >= b.y and my <= b.y + b.h then return islem[b.ad]() end
    end
end

mp.add_forced_key_binding("MBTN_LEFT", "adim-tik", tik)
mp.add_forced_key_binding("MBTN_LEFT_DBL", "adim-tik2", tik)
