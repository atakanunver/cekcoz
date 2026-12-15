-- Adım adım mod: video kendi akar; alt bantta etiket + dokunmatik butonlar HEP görünür. mpv 0.35 Lua (5.2: "//" yok).
local ov = mp.create_osd_overlay("ass-events")
local mode = "oynat"      -- "oynat" | "ipucu" | "son" (video sonu, keep-open)
local gecici = nil        -- kısa süreli bant mesajı (Bildirildi...)
local gecici_zaman = nil
local tepki = nil         -- nil | "begen" | "begenme" (seçili vurgulu kalır)
local gonderiliyor = false
local buton = {}
local BANT = 150
local ipucu_bekle = false
local ipucu_hazir = false
local ipucu_yeniden = false
local yayin_url = nil
local qr_matris = nil
local durum_sorgulandi = false

local function bolumler() return mp.get_property_native("chapter-list") or {} end
local function bolum() return math.max(mp.get_property_number("chapter") or 0, 0) end
local function ipucu_var()
    local bl = bolumler()
    return #bl > 0 and bl[1].title == "İpucu"
end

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

local function json_str(s, anahtar)
    if not s then return nil end
    local v = s:match('"' .. anahtar .. '"%s*:%s*"([^"]*)"')
    if v then v = v:gsub("\\/", "/") end
    return v
end

local function json_qr(s)
    if not s then return nil end
    local dizi = s:match('"qr"%s*:%s*%[([^%]]*)%]')
    if not dizi then return nil end
    local m = {}
    for satir in dizi:gmatch('"([01]+)"') do
        m[#m + 1] = satir
    end
    if #m == 0 then return nil end
    return m
end

local function kisa_url(u)
    if not u or u == "" then return "" end
    local s = u:gsub("^https?://", ""):gsub("/$", ""):gsub("[{}\\]", "")
    if #s > 32 then s = s:sub(1, 31) .. "…" end
    return s
end

local function qr_ciz(ev, w, h)
    if not qr_matris or #qr_matris == 0 then return end
    local rows = #qr_matris
    local cols = #(qr_matris[1] or "")
    if cols == 0 then return end
    local boyut = math.max(rows, cols)
    local hedef = math.min(280, math.max(120, math.min(math.floor(math.min(w, h) * 0.28), h - BANT - 120)))
    local m = math.max(2, math.floor(hedef / boyut))
    local qr_w, qr_h = cols * m, rows * m
    local pad = math.max(16, m * 4)
    local kisa = kisa_url(yayin_url)
    local alt_h = kisa ~= "" and 48 or 28
    local kart_w = math.max(qr_w + 2 * pad, kisa ~= "" and 232 or 180)
    local kart_h = pad + qr_h + 8 + alt_h
    local kx = w - kart_w - 24
    local ky = 24
    local qx = kx + math.floor((kart_w - qr_w) / 2)
    local qy = ky + pad

    ev[#ev + 1] = string.format(
        "{\\an7\\pos(%d,%d)\\bord2\\shad0\\3c&H2A2A2A&\\1c&HFFFFFF&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}",
        kx, ky, kart_w, kart_w, kart_h, kart_h
    )
    local parcalar = {}
    for r, satir in ipairs(qr_matris) do
        local y0 = (r - 1) * m
        local y1 = r * m
        local len = #satir
        local c = 1
        while c <= len do
            if satir:sub(c, c) == "1" then
                local c0 = c
                while c <= len and satir:sub(c, c) == "1" do
                    c = c + 1
                end
                local x0 = (c0 - 1) * m
                local x1 = (c - 1) * m
                parcalar[#parcalar + 1] = string.format("m %d %d l %d %d l %d %d l %d %d", x0, y0, x1, y0, x1, y1, x0, y1)
            else
                c = c + 1
            end
        end
    end
    if #parcalar > 0 then
        ev[#ev + 1] = string.format("{\\an7\\pos(%d,%d)\\bord0\\shad0\\1c&H000000&\\p1}%s{\\p0}", qx, qy, table.concat(parcalar, " "))
    end
    local cx = kx + math.floor(kart_w / 2)
    local ty = qy + qr_h + 16
    ev[#ev + 1] = string.format("{\\an5\\pos(%d,%d)\\fs20\\b1\\bord0\\shad0\\1c&H1A1A1A&}Evde izle", cx, ty)
    if kisa ~= "" then
        ev[#ev + 1] = string.format("{\\an5\\pos(%d,%d)\\fs13\\b0\\bord0\\shad0\\1c&H555555&}%s", cx, ty + 20, kisa)
    end
end

local function toplam()
    local bl = bolumler()
    local n = 0
    for _, b in ipairs(bl) do
        if b.title ~= "İpucu" and b.title ~= "Cevap" then
            n = n + 1
        end
    end
    return n
end

local function etiket_yap(c, tamam)
    local bl = bolumler()
    local b = bl[c + 1]
    if not b then return "" end
    if b.title == "İpucu" then
        if mode == "ipucu" then
            return "İpucu tamamlandı — önce sınıfça düşünelim"
        end
        return "İpucu"
    end
    if b.title == "Cevap" then return "Cevap" end
    local no = c + 1
    if #bl > 0 and bl[1].title == "İpucu" then no = no - 1 end
    return string.format(tamam and "Adım %d/%d tamamlandı — %s" or "Adım %d/%d — %s", no, toplam(), b.title or "")
end

local function ciz()
    local w = mp.get_property_number("osd-width") or 1280
    local h = mp.get_property_number("osd-height") or 720
    ov.res_x, ov.res_y = w, h
    local ev = {}
    buton = {}
    ev[#ev + 1] = string.format("{\\an7\\pos(0,%d)\\bord0\\1c&H000000&\\1a&H40&\\p1}m 0 0 l %d 0 l %d %d l 0 %d{\\p0}", h - BANT, w, w, BANT, BANT)
    local metin = gecici
    if not metin then
        if mode == "son" and tepki ~= "begen" then
            metin = "Cevap — 👍 Beğen ile çözüm okul portalında öğrencilere açılır"
        elseif mode == "ipucu" then
            metin = "İpucu tamamlandı — önce sınıfça düşünelim"
        else
            metin = etiket_yap(bolum(), mode == "son")
        end
    end
    if metin ~= "" then
        ev[#ev + 1] = string.format("{\\an8\\pos(%d,%d)\\fs24\\b1\\bord2\\3c&H000000&\\1c&HFFFFFF&}%s", math.floor(w / 2), h - BANT + 12, metin)
    end
    local begen = { "Beğen", "adim-begen", tepki == "begen" and "327D2E" or "645A45", "begen" }
    local begenme = { "Beğenme", "adim-begenme", tepki == "begenme" and "2828C6" or "645A45", "begenme" }
    local liste
    if mode == "ipucu" then
        liste = { { "⟲ İpucunu Tekrar", "adim-ipucu-tekrar", "7A3A1F" },
                  { "▶ Tam Çözümü Aç", "adim-tam-cozum", "327D2E" },
                  { "✕ Kapat", "adim-kapat", "1F1F9A" } }
    elseif mode == "son" then
        liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Baştan", "adim-bastan", "7A3A1F" },
                  begen, begenme, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
    else
        local dd = mp.get_property_bool("pause") and { "▶ Devam", "adim-durdevam", "3A7A1F" } or { "⏸ Dur", "adim-durdevam", "3A7A1F" }
        liste = { { "◀ Önceki", "adim-onceki", "7A3A1F" }, { "⟲ Tekrar", "adim-tekrar", "7A3A1F" },
                  dd, begen, begenme, { "✕ Kapat", "adim-kapat", "1F1F9A" } }
    end
    local gap = 14
    local max_bw = mode == "ipucu" and 340 or 270
    local bw = math.min(max_bw, math.floor((w - (#liste + 1) * gap) / #liste))
    local bh = 80
    local fs = bw < 270 and 26 or (mode == "ipucu" and 28 or 32)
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
    if mode == "son" and tepki == "begen" and qr_matris and #qr_matris > 0 then
        qr_ciz(ev, w, h)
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
local function bastan()
    if ipucu_var() then
        ipucu_yeniden = true
        ipucu_bekle = false
        mode = "oynat"
    end
    git(0)
    ciz()
end
local function ipucu_tekrar()
    ipucu_yeniden = ipucu_var()
    ipucu_bekle = false
    mode = "oynat"
    git(0)
    ciz()
end
local function tam_cozum()
    ipucu_yeniden = false
    ipucu_bekle = false
    mode = "oynat"
    git(#bolumler() >= 2 and 1 or 0)
    ciz()
end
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

local function yayin_uygula(stdout)
    local u = json_str(stdout, "yayin_url")
    local q = json_qr(stdout)
    if u and u ~= "" then yayin_url = u end
    if q then qr_matris = q end
end

local function durum_sorgula()
    if durum_sorgulandi then return end
    local py, betik, jid = mp.get_opt("adim-python"), mp.get_opt("adim-betik"), is_id()
    if not py or not betik or py == "" or betik == "" or jid == "" then return end
    durum_sorgulandi = true
    mp.command_native_async(
        { name = "subprocess", args = { py, betik, jid, "durum" }, playback_only = false, capture_stdout = true },
        function(ok, res)
            if ok and res and res.status == 0 and res.stdout then
                if json_str(res.stdout, "tur") == "begen" then
                    if tepki == nil then tepki = "begen" end
                    if tepki == "begen" then
                        yayin_uygula(res.stdout)
                        ciz()
                    end
                end
            end
        end
    )
end

local function tepki_bildir(tur)
    if gonderiliyor or tepki == tur then return end
    local py, betik = mp.get_opt("adim-python"), mp.get_opt("adim-betik")
    if not py or not betik or py == "" or betik == "" then return mesaj("Gönderilemedi", 3) end
    local onceki_tepki = tepki
    local onceki_url, onceki_qr = yayin_url, qr_matris
    tepki = tur
    if tur == "begenme" then
        yayin_url, qr_matris = nil, nil
    end
    gonderiliyor = true
    ciz()
    mp.command_native_async(
        { name = "subprocess", args = { py, betik, is_id(), tur }, playback_only = false, capture_stdout = true },
        function(ok, res)
            gonderiliyor = false
            if ok and res and res.status == 0 then
                if tur == "begen" and res.stdout then
                    yayin_uygula(res.stdout)
                elseif tur == "begenme" then
                    yayin_url, qr_matris = nil, nil
                end
                mesaj("Kaydedildi, teşekkürler", 3)
            else
                tepki = onceki_tepki
                yayin_url, qr_matris = onceki_url, onceki_qr
                mesaj("Gönderilemedi", 3)
            end
        end
    )
end
local function begen() tepki_bildir("begen") end
local function begenme() tepki_bildir("begenme") end

local islem = { ["adim-onceki"] = onceki, ["adim-tekrar"] = tekrar, ["adim-durdevam"] = durdevam, ["adim-bastan"] = bastan,
                ["adim-kapat"] = kapat, ["adim-begen"] = begen, ["adim-begenme"] = begenme,
                ["adim-ipucu-tekrar"] = ipucu_tekrar, ["adim-tam-cozum"] = tam_cozum }
for ad, f in pairs(islem) do mp.register_script_message(ad, f) end

local function ipucu_ilk_kontrol()
    local bl = bolumler()
    if #bl == 0 then return end
    if not ipucu_hazir then
        ipucu_hazir = true
        ipucu_bekle = bl[1].title == "İpucu"
    end
    ciz()
end

local function ipucu_kontrol(t, c)
    if not ipucu_bekle then return end
    local bl = bolumler()
    if #bl < 2 or bl[1].title ~= "İpucu" then return end
    local sinir = bl[2].time or 0
    local esik = math.max(0, sinir - 0.15)
    local gecti = (c ~= nil and c >= 1) or (t ~= nil and t >= sinir)
    if gecti or (t ~= nil and t >= esik) then
        ipucu_bekle = false
        mode = "ipucu"
        mp.set_property_bool("pause", true)
        if gecti then
            mp.commandv("seek", string.format("%.3f", esik), "absolute+exact")
        end
        ciz()
    end
end

mp.observe_property("chapter-list", "native", function() ipucu_ilk_kontrol() end)
mp.observe_property("time-pos", "number", function(_, t)
    if ipucu_yeniden and t ~= nil then
        local bl = bolumler()
        if #bl >= 2 and t < math.max(0, (bl[2].time or 0) - 0.15) then
            ipucu_yeniden = false
            ipucu_bekle = bl[1].title == "İpucu"
        end
        return
    end
    ipucu_kontrol(t, mp.get_property_number("chapter"))
end)
mp.observe_property("chapter", "number", function(_, c)
    ipucu_kontrol(mp.get_property_number("time-pos"), c)
    ciz()
end)
mp.observe_property("pause", "bool", function() ciz() end)
mp.observe_property("osd-width", "number", function() ciz() end)
mp.observe_property("osd-height", "number", function() ciz() end)

mp.observe_property("eof-reached", "bool", function(_, e)
    if e then
        if #bolumler() == 0 then return mp.command("quit") end
        mode = "son"
    elseif mode ~= "ipucu" then
        mode = "oynat"
    end
    ciz()
end)

mp.register_event("file-loaded", function()
    ipucu_hazir = false
    ipucu_ilk_kontrol()
    durum_sorgula()
end)

mp.register_event("playback-restart", function()
    if ipucu_yeniden then
        ipucu_yeniden = false
        ipucu_bekle = ipucu_var()
    end
end)

local function tik()
    local mx, my = mp.get_mouse_pos()
    for _, b in ipairs(buton) do
        if mx >= b.x and mx <= b.x + b.w and my >= b.y and my <= b.y + b.h then return islem[b.ad]() end
    end
    if mode == "ipucu" then return tam_cozum() end
    durdevam()
end

mp.add_forced_key_binding("MBTN_LEFT", "adim-tik", tik)
mp.add_forced_key_binding("MBTN_LEFT_DBL", "adim-tik2", tik)
ipucu_ilk_kontrol()
durum_sorgula()
ciz()
