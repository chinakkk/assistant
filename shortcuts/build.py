"""Сборка Быстрых команд iPhone: python3 build.py <папка> [secrets.json].

Ключи, адреса и сохранённые места — только в secrets.json (его нет в git, образец — secrets.example.json).
"""
import json
import os
import sys

from sclib import Shortcut, V, INPUT, REPEAT, save, COLORS, GLYPHS

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "v" + open(os.path.join(HERE, "version.txt")).read().strip()
CFG = json.load(open(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "secrets.json"),
                     encoding="utf-8"))

IS, IS_NOT, HAS, HAS_NOT = Shortcut.IS, Shortcut.IS_NOT, Shortcut.HAS, Shortcut.HAS_NOT

R_UBER = r"^\s*((вызови|закажи|открой)\s+)?(мне\s+)?(убер|uber)([\s.,!?]|$)"
R_TAXI = r"^\s*((вызови|закажи|открой)\s+)?(мне\s+)?(такси|яндекс\s*такси|яндекс\s*(go|го))([\s.,!?]|$)"
R_2GIS = r"^\s*((открой|найди|покажи|построй|проложи|сделай)\s+)?(мне\s+)?((маршрут|путь|дорогу)\s+)?((в|во|на|через)\s+)?(2\s*-?\s*гис|2\s*gis|два\s*гис|дубль\s*гис)([\s.,!?]|$)"
R_CANCEL = r"(^|[^а-яё])(отмена|отбой|отменяю)([^а-яё]|$)"
# после «2ГИС»: «найди/покажи мне …» и знаки препинания по краям (диктовка ставит точку в конце)
R_2GIS_TRIM = r"^[\s.,!?]*((найди|покажи|открой|поищи|ищи)\s+)?(мне\s+)?|[\s.,!?]+$"
# «Поделиться»: типы ввода («Получить тип»; названия бывают по-английски и по-русски)
R_SHARE_IMAGE = r"image|изображ|photo|фото|снимок"
R_SHARE_WEB = r"safari|web|веб|url|ссылк|article|стать"
R_SHARE_FILE = r"pdf|file|файл|документ|document|video|видео|audio|аудио"
R_URL = r"https?://[^\s<>\"']+"
R_CLEAN = r"^\s*((вызови|закажи|открой|найди|покажи|построй|проложи|сделай)\s+)?(мне\s+)?((маршрут|путь|дорогу)\s+)?((в|во|на|через)\s+)?(такси|яндекс\s*такси|яндекс\s*(go|го)|убер|uber|2\s*-?\s*гис|2\s*gis|два\s*гис|дубль\s*гис)[\s.,!?]*((маршрут|путь|дорогу)\s+)?((до|к|ко|в|во|на)\s+)?"

def _plain(t):
    """Текст из настроек внутри JSON-строки запроса Gemini: без кавычек и обратных слэшей."""
    return str(t).replace('"', "").replace("\\", "").replace("\n", " ")


def places():
    """Сохранённые места из secrets.json: метка (ДОМ), название, когда так отвечать, адрес(а)."""
    out = []
    for p in CFG.get("places", []):
        addrs = p.get("addresses") or [{"address": p.get("address", "")}]
        addrs = [a for a in addrs if a.get("address", "").strip()]
        if addrs:
            out.append(dict(p, addresses=addrs))
    return out


def gemini_prompt():
    rules = " ".join(f"Если {_plain(p['say'])}, ответь {p['label']}." for p in places())
    examples = "".join(f"{_plain(p['example'])} => {p['label']}; " for p in places() if p.get("example"))
    return ('{"contents":[{"parts":[{"text":"Ты выделяешь место из голосовой команды для карт. '
        'Команда распознана голосом, возможны ошибки. Ответь одной строкой, без кавычек и пояснений: '
        'только то, что нужно искать на карте (название заведения, адрес или вид места) так, как его ввели '
        'бы в поиск 2ГИС. Убери служебные слова: такси, убер, яндекс го, 2ГИС, открой, найди, покажи, '
        'построй, проложи, маршрут, до, к, в, на, рядом, ближайший, пешком, на машине, на автобусе, '
        'как оно называлось и похожие. Исправь явные ошибки распознавания в названиях улиц и заведений. '
        'Адрес пиши как улица и номер дома, по-русски, с типом улицы, если он назван (проспект Достык 41, '
        'улица Абая 10). Если в команде назван город, напиши его первым и поставь после него запятую '
        '(Астана, Байтерек); если город не назван, не добавляй его. Других запятых не ставь. '
        + rules + ' Если места в команде нет, ответь НЕТ. Примеры: такси до той пекарни как она '
        'называлась базилик => Базилик; такси до меги => Мега; ' + examples +
        'убер до абая 10 => улица Абая 10; такси до проспекта достык 41 => проспект Достык 41; '
        'такси до байтерека в астане => Астана, Байтерек; такси => НЕТ. Команда: ')


GEMINI_TAIL = '"}]}]}'

YANDEX = "https://3.redirect.appmetrica.yandex.com/route?"
YA_TRACK = "&appmetrica_tracking_id=1178268795219780156"
TG_SEND = ("https://api.telegram.org/bot", V("bot_token"), "/sendDocument")


def github_dispatch(s, payload):
    """Отправка ассистенту. Успех — пустой ответ (204); ошибка GitHub — уведомление с её текстом."""
    r = s.request(("https://api.github.com/repos/", V("data_repo"), "/dispatches"),
              headers=[("text", "Authorization", ("Bearer ", V("github_token"))),
                       ("text", "Accept", "application/vnd.github+json")],
              body_type="JSON",
              body=[("text", "event_type", "cmd"), ("dict", "client_payload", payload)])
    # успех — пустой ответ 204; «Значение словаря» на пустом ответе может упасть, поэтому ищем текстом
    s.setvar("Ответ_GH", s.match(r, r'"message"\s*:\s*"[^"]*"'))
    s.if_count(filled(s, "Ответ_GH"), True)
    s.notify("⚠️ Не отправлено ассистенту. GitHub: ", V("Ответ_GH"))
    s.end()


def tg_upload(s, file_ref, caption_var, mark="📎 "):
    r = s.request(TG_SEND, body_type="Form", body=[
        ("text", "chat_id", (V("chat_id"),)),
        ("file", "document", file_ref),
        ("text", "caption", (mark, V(caption_var))),
        ("text", "disable_notification", "true")])
    s.setvar("Ответ_TG", r)  # при ошибке — текст ответа Telegram в уведомлении
    return s.dictpath(r, "result", "document", "file_id")


def yandex_error(s, var):
    """Ошибка Яндекса бывает XML (<message>Invalid api key</message>), а не JSON: «Значение словаря»
    на ней падает. Достаём текст из <message>, без него — начало ответа."""
    t = s.replace(V(var), r"^[\s\S]*<message>([^<]*)</message>[\s\S]*$", "$1", True)
    return s.match(t, r"^[^\n]{0,120}")


def filled(s, var):
    """Совпадения с \\S: пустой список, если в переменной пусто или одни пробелы. Надёжнее, чем
    «имеет любое значение» на тексте: пустая строка из «Текста» может считаться значением."""
    return s.match(V(var), r"\S")


def coord(s, loc, prop, name):
    v = s.locprop(loc, prop)
    v = s.replace(v, ",", ".", False)
    s.setvar(name, v)


def saved_places(s, items, i=0):
    """Цепочка «Если Место = МЕТКА → Адрес». У места может быть несколько адресов с регуляркой
    города («city»): берётся тот, что в городе, где вы сейчас; последний — по умолчанию."""
    if i == len(items):
        return
    p = items[i]
    s.if_(V("Место"), IS, p["label"])
    addrs = p["addresses"]
    if any(a.get("city") for a in addrs[:-1]):
        s.setvar("Город_сейчас", s.locprop(V("Я"), "City"))

    def by_city(j):
        a = addrs[j]
        if a.get("city") and j < len(addrs) - 1:
            s.if_count(s.match(V("Город_сейчас"), a["city"]), True)
            s.textvar("Адрес", a["address"])
            s.else_()
            by_city(j + 1)
            s.end()
        else:
            s.textvar("Адрес", a["address"])
    by_city(0)
    s.textvar("Цель_название", p.get("title") or p["label"])
    if i + 1 < len(items):
        s.else_()
        saved_places(s, items, i + 1)
    s.end()


# =================================================================== Part 1
def main_shortcut():
    s = Shortcut(VERSION)
    # --- A. Settings
    for name in ["github_token", "data_repo", "bot_token", "chat_id", "gemini_key",
                 "gemini_model", "yandex_key", "yandex_search_key"]:
        s.textvar(name, CFG.get(name, "ВСТАВЬ_" + name.upper()))

    # --- Б. Dictation
    s.setvar("Команда", s.dictate("On Tap"))  # запись до нажатия «Стоп»
    s.setvar("КМ", s.lower(V("Команда")))
    s.if_count(filled(s, "Команда"), False)
    s.notify("🎤 Ничего не услышал — команда не отправлена")
    s.stop()
    s.end()
    s.textvar("Файлы", "")
    s.textvar("Режим", "")

    # --- В. Mode
    s.setvar("M_uber", s.match(V("КМ"), R_UBER))
    s.setvar("M_taxi", s.match(V("КМ"), R_TAXI))
    s.setvar("M_2gis", s.match(V("КМ"), R_2GIS))
    s.if_count(V("M_uber"), True)
    s.textvar("Режим", "uber")
    s.else_()
    s.if_count(V("M_taxi"), True)
    s.textvar("Режим", "yandex")
    s.else_()
    s.if_count(V("M_2gis"), True)
    s.textvar("Режим", "2gis")
    s.end()
    s.end()
    s.end()

    # --- Г. Maps
    s.if_count(filled(s, "Режим"), True)
    # Г0 отмена: «… отмена» / «отбой» в любом месте фразы — ничего не открываем
    s.if_count(s.match(V("КМ"), R_CANCEL), True)
    s.notify("❌ Отменено")
    s.stop()
    s.end()

    # Г1 2ГИС — без нейросети и геопозиции: что сказано после «2ГИС», то и набирается в поиске
    s.if_(V("Режим"), IS, "2gis")
    s.setvar("Место", s.replace(V("Команда"), R_CLEAN, "", True))
    s.setvar("Место", s.replace(V("Место"), R_2GIS_TRIM, "", True))
    s.if_count(filled(s, "Место"), False)
    s.textvar("Ссылка", "dgis://")
    s.textvar("Сообщение", "")
    s.else_()
    s.setvar("Место_URL", s.urlencode(V("Место")))
    s.textvar("Ссылка", "dgis://2gis.ru/search/", V("Место_URL"))
    s.textvar("Сообщение", "")
    s.end()
    s.else_()

    # Г2 такси / Uber
    s.setvar("Я", s.location())
    coord(s, V("Я"), "Latitude", "Я_шир")
    coord(s, V("Я"), "Longitude", "Я_дол")
    # Gemini выделяет место из свободной фразы
    s.setvar("Команда_JSON", s.replace(V("Команда"), r'["\\\r\n]', " ", True))
    s.textvar("Тело_Gemini", gemini_prompt(), V("Команда_JSON"), GEMINI_TAIL)
    url = s.text("https://generativelanguage.googleapis.com/v1beta/models/",
                 V("gemini_model"), ":generateContent")
    r = s.request((url,),
                  headers=[("text", "Content-Type", "application/json"),
                           ("text", "x-goog-api-key", (V("gemini_key"),))],
                  body_type="File", file=V("Тело_Gemini"))
    c = s.dictval(r, "candidates")
    c = s.item(c, "First Item")
    c = s.dictpath(c, "content", "parts")
    c = s.item(c, "Last Item")
    c = s.dictval(c, "text")
    s.setvar("Место", s.replace(c, r'^\s+|\s+$|["«»]', "", True))
    # запасной вариант, если Gemini не ответил
    s.if_count(filled(s, "Место"), False)
    s.setvar("Место", s.replace(V("КМ"), R_CLEAN, "", True))
    s.end()
    s.if_count(filled(s, "Место"), False)
    s.textvar("Место", "НЕТ")
    s.end()
    # сохранённые места (secrets.json → places): метка от Gemini → адрес текстом
    s.textvar("Адрес", "")
    s.textvar("Цель_название", "")
    saved_places(s, places())
    s.if_count(filled(s, "Адрес"), True)
    s.textvar("Место", V("Адрес"))
    s.end()

    # координаты цели
    s.textvar("Найдено", "нет")
    s.textvar("Цель_шир", "")
    s.textvar("Цель_дол", "")
    s.textvar("Подсказка", "")
    s.if_(V("Место"), IS_NOT, "НЕТ")
    # Где искать. Город назван (сохранённый адрес или «Астана, Байтерек» от Gemini — с запятой) — как есть,
    # область вокруг меня только подсказка. Иначе — текущий город и строго ~10×10 км вокруг меня, радиус ~5 км (rspn=1):
    # «Достык 89» не уедет на одноимённую улицу в пригороде.
    s.textvar("Около", "&ll=", V("Я_дол"), ",", V("Я_шир"), "&spn=0.13,0.09")
    s.textvar("Запрос", V("Место"))
    s.textvar("Область", V("Около"))
    s.if_count(s.match(V("Место"), ","), False)
    s.textvar("Запрос", s.locprop(V("Я"), "City"), ", ", V("Место"))
    s.textvar("Область", V("Около"), "&rspn=1")
    s.end()
    s.setvar("Запрос_URL", s.urlencode(V("Запрос")))
    # Адрес (сохранённое место или в месте есть цифра: «Достык 41») — геокодер Яндекса.
    s.textvar("Это_адрес", "нет")
    s.if_count(filled(s, "Адрес"), True)
    s.textvar("Это_адрес", "да")
    s.else_()
    s.if_count(s.match(V("Место"), r"\d"), True)
    s.textvar("Это_адрес", "да")
    s.end()
    s.end()
    s.if_(V("Это_адрес"), IS, "да")
    r = s.request(("https://geocode-maps.yandex.ru/v1/?apikey=", V("yandex_key"),
                   "&geocode=", V("Запрос_URL"), "&format=json&lang=ru_RU&results=1",
                   V("Область")), method="GET")
    s.setvar("Ответ_Я", r)
    s.if_count(s.match(V("Ответ_Я"), r"^\s*\{"), True)
    g = s.dictpath(V("Ответ_Я"), "response", "GeoObjectCollection", "featureMember")
    g = s.item(g, "First Item")
    s.setvar("Гео", s.dictval(g, "GeoObject"))
    s.setvar("Точность", s.dictpath(V("Гео"), "metaDataProperty", "GeocoderMetaData", "precision"))
    s.setvar("Я_название", s.dictval(V("Гео"), "name"))
    pos = s.split(s.dictpath(V("Гео"), "Point", "pos"), " ")  # «долгота широта»
    s.setvar("Цель_дол", s.item(pos, "First Item"))
    s.setvar("Цель_шир", s.item(pos, "Last Item"))
    # Берём только точный дом (exact) или тот же номер с другим корпусом (number);
    # «соседний дом» (near), «улица» (street) и т. п. — не найдено.
    s.if_count(s.match(V("Точность"), "^(exact|number)$"), True)
    s.if_count(filled(s, "Цель_шир"), True)
    s.textvar("Найдено", "да")
    s.if_count(filled(s, "Цель_название"), False)
    s.textvar("Цель_название", V("Я_название"))
    s.end()
    s.end()
    s.else_()
    s.if_count(filled(s, "Я_название"), True)
    s.textvar("Подсказка", " (Яндекс нашёл только «", V("Я_название"), "»)")
    s.else_()
    s.textvar("Подсказка", " (Яндекс: ", s.dictval(V("Ответ_Я"), "message"), ")")
    s.end()
    s.end()
    s.else_()
    s.textvar("Подсказка", " (Яндекс: ", yandex_error(s, "Ответ_Я"), ")")
    s.end()
    s.else_()
    # Заведение или достопримечательность («Мега», «Астана, Байтерек») — поиск по организациям Яндекса
    # (если ключ вставлен); нет ключа, ошибка или пусто — поиск компаний Apple рядом.
    s.if_count(s.match(V("yandex_search_key"), r"^(?!ВСТАВЬ)\S"), True)
    r = s.request(("https://search-maps.yandex.ru/v1/?apikey=", V("yandex_search_key"),
                   "&text=", V("Запрос_URL"), "&type=biz&lang=ru_RU&results=1", V("Область")),
                  method="GET")
    s.setvar("Ответ_П", r)
    s.if_count(s.match(V("Ответ_П"), r"^\s*\{"), True)
    s.setvar("Орг", s.item(s.dictval(V("Ответ_П"), "features"), "First Item"))
    s.setvar("Я_название", s.dictpath(V("Орг"), "properties", "name"))
    xy = s.dictpath(V("Орг"), "geometry", "coordinates")  # [долгота, широта]
    s.setvar("Цель_дол", s.replace(s.item(xy, "First Item"), ",", ".", False))
    s.setvar("Цель_шир", s.replace(s.item(xy, "Last Item"), ",", ".", False))
    s.if_count(filled(s, "Цель_шир"), True)
    s.textvar("Найдено", "да")
    s.textvar("Цель_название", V("Я_название"))
    s.end()
    s.else_()
    s.textvar("Подсказка", " (Яндекс: ", yandex_error(s, "Ответ_П"), ")")
    s.end()
    s.end()
    s.if_(V("Найдено"), IS, "нет")
    s.setvar("Результаты", s.search_local(V("Место"), V("Я"), 5))
    s.if_count(V("Результаты"), True)
    s.setvar("Цель", s.item(V("Результаты"), "First Item"))
    coord(s, V("Цель"), "Latitude", "Цель_шир")
    coord(s, V("Цель"), "Longitude", "Цель_дол")
    s.setvar("Цель_название", s.locprop(V("Цель"), "Name"))
    s.textvar("Найдено", "да")
    s.end()
    s.end()
    s.end()
    s.end()
    s.setvar("Название_URL", s.urlencode(V("Цель_название")))

    s.if_(V("Режим"), IS, "yandex")
    s.if_(V("Найдено"), IS, "да")
    s.textvar("Ссылка", YANDEX, "start-lat=", V("Я_шир"), "&start-lon=", V("Я_дол"),
              "&end-lat=", V("Цель_шир"), "&end-lon=", V("Цель_дол"), YA_TRACK)
    s.textvar("Сообщение", "")
    s.else_()
    s.textvar("Ссылка", YANDEX, "start-lat=", V("Я_шир"), "&start-lon=", V("Я_дол"), YA_TRACK)
    s.if_(V("Место"), IS, "НЕТ")
    s.textvar("Сообщение", "")
    s.else_()
    s.textvar("Сообщение", "⚠️ Адрес «", V("Место"), "» не найден", V("Подсказка"),
              " — открыл такси без адреса")
    s.end()
    s.end()
    s.else_()
    s.if_(V("Найдено"), IS, "да")
    s.textvar("Ссылка", "https://m.uber.com/ul/?action=setPickup&pickup=my_location"
              "&dropoff%5Blatitude%5D=", V("Цель_шир"), "&dropoff%5Blongitude%5D=", V("Цель_дол"),
              "&dropoff%5Bnickname%5D=", V("Название_URL"))
    s.textvar("Сообщение", "")
    s.else_()
    s.textvar("Ссылка", "https://m.uber.com/ul/?action=setPickup&pickup=my_location")
    s.if_(V("Место"), IS, "НЕТ")
    s.textvar("Сообщение", "")
    s.else_()
    s.textvar("Сообщение", "⚠️ Адрес «", V("Место"), "» не найден", V("Подсказка"),
              " — открыл Uber без адреса")
    s.end()
    s.end()
    s.end()
    s.end()

    s.if_count(filled(s, "Сообщение"), True)  # уведомления только о проблемах
    s.notify(V("Сообщение"))
    s.end()
    s.openurl(V("Ссылка"))
    s.stop()
    s.end()  # from step 45

    # --- Д. Latest photo / screenshot
    m = s.match(V("КМ"), r"последн\S*\s+(фот|скрин|снимк|снимок|картинк)")
    s.if_count(m, True)
    m2 = s.match(V("КМ"), r"последн\S*\s+скрин")
    s.if_count(m2, True)
    s.setvar("Картинка", s.latest_screenshot())
    s.else_()
    s.setvar("Картинка", s.latest_photo())
    s.end()
    s.setvar("JPEG", s.to_jpeg(V("Картинка")))
    s.setvar("Файлы", tg_upload(s, V("JPEG"), "Команда"))
    s.if_count(filled(s, "Файлы"), False)
    s.notify("⚠️ Фото не загрузилось — отправляю без него. Telegram: ",
             s.dictval(V("Ответ_TG"), "description"))
    s.end()
    s.end()

    # --- Д2. Буфер обмена: только если в команде «скопир…», «буфер» или «ссылк…»
    s.textvar("Буфер", "")
    s.if_count(s.match(V("КМ"), "скопир|буфер|ссылк"), True)
    s.setvar("Скопировано", s.clipboard())
    s.if_count(s.match(s.item_type(V("Скопировано")), "image|изображ|фото|photo"), True)
    s.setvar("ID_буфера", tg_upload(s, s.to_jpeg(V("Скопировано")), "Команда", "📋 "))
    s.if_count(filled(s, "ID_буфера"), False)
    s.notify("⚠️ Картинка из буфера не загрузилась — отправляю без неё. Telegram: ",
             s.dictval(V("Ответ_TG"), "description"))
    s.else_()
    s.textvar("Файлы", V("Файлы"), "\n", V("ID_буфера"))
    s.end()
    s.else_()
    s.setvar("Буфер", s.match(s.text_from(V("Скопировано")), r"^[\s\S]{1,4000}"))
    s.if_count(filled(s, "Буфер"), False)
    s.notify("⚠️ Буфер обмена пуст — отправляю без него")
    s.end()
    s.end()
    s.end()

    # --- Е. Send to assistant
    github_dispatch(s, [("text", "text", (V("Команда"),)), ("text", "files", (V("Файлы"),)),
                        ("text", "clipboard", (V("Буфер"),))])
    return s


# =================================================================== Part 2
def share_shortcut():
    s = Shortcut(VERSION)
    for name in ["github_token", "data_repo", "bot_token", "chat_id"]:
        s.textvar(name, CFG.get(name, "ВСТАВЬ_" + name.upper()))
    s.setvar("Комментарий", s.dictate("On Tap"))  # запись до нажатия «Стоп»
    s.textvar("Файлы", "")
    s.textvar("Приложение", "")

    # Что прислали: тип решает раньше содержимого. Раньше ссылку искали «Получить URL из ввода», а при
    # осечке брали «изображения из ввода» — у веб-страницы это картинки со страницы, у видео YouTube — превью/файл.
    s.setvar("Типы", s.text(s.item_type(INPUT)))
    s.textvar("Вид", "")
    # 1. Фото из галереи / скриншот
    s.if_count(s.match(V("Типы"), R_SHARE_IMAGE), True)
    s.if_count(s.match(V("Типы"), R_SHARE_WEB), False)
    s.textvar("Вид", "фото")
    s.end()
    s.end()
    # 2. Ссылка: страница Safari, ссылка из приложения (YouTube и т. п.) — берём одну, первую
    s.if_count(filled(s, "Вид"), False)
    s.if_count(s.match(V("Типы"), R_SHARE_FILE), False)
    s.textvar("Кандидаты", s.urls_from(INPUT), "\n", INPUT)
    s.if_count(s.match(V("Типы"), "safari"), True)
    s.textvar("Кандидаты", s.safari_url(INPUT), "\n", V("Кандидаты"))
    s.end()
    s.setvar("Ссылки", s.match(V("Кандидаты"), R_URL))
    s.if_count(V("Ссылки"), True)
    s.setvar("Ссылка", s.item(V("Ссылки"), "First Item"))
    s.textvar("Вид", "ссылка")
    s.end()
    s.end()
    s.end()
    # 3. Остальное с картинками (не файл): изображения из ввода
    s.if_count(filled(s, "Вид"), False)
    s.if_count(s.match(V("Типы"), R_SHARE_FILE), False)
    s.setvar("Картинки", s.images_from(INPUT))
    s.if_count(V("Картинки"), True)
    s.textvar("Вид", "фото")
    s.end()
    s.end()
    s.end()
    # 4. Текст / 5. файл
    s.if_count(filled(s, "Вид"), False)
    s.if_count(s.match(s.file_ext(INPUT), r"^(txt|rtf|rtfd|html?)$"), True)
    s.textvar("Вид", "текст")
    s.else_()
    s.textvar("Вид", "файл")
    s.end()
    s.end()

    s.if_(V("Вид"), IS, "ссылка")
    s.textvar("Приложение", "Ссылка: ", V("Ссылка"))
    s.else_()
    s.if_(V("Вид"), IS, "фото")
    s.setvar("Картинки", s.images_from(INPUT))
    # «Объекты в диапазоне 1–10» падает, если фото меньше 10, — диапазон только когда их больше
    s.setvar("Фото_до10", V("Картинки"))
    s.if_count(s.match(s.count(V("Картинки")), r"^([1-9]|10)$"), False)
    s.setvar("Фото_до10", s.item(V("Картинки"), "Items in Range", 1, 10))
    s.end()
    s.repeat_each(V("Фото_до10"))
    jpg = s.to_jpeg(REPEAT)
    s.append("СписокФайлов", tg_upload(s, jpg, "Комментарий"))
    s.end()
    s.setvar("Файлы", s.combine(V("СписокФайлов")))
    n = s.count(V("СписокФайлов"))
    s.textvar("Приложение", "Фото: ", n)
    s.else_()
    s.if_(V("Вид"), IS, "текст")
    t = s.text_from(INPUT)
    t = s.match(t, r"^[\s\S]{1,4000}")
    s.textvar("Приложение", "Текст: ", t)
    s.else_()
    s.setvar("Файлы", tg_upload(s, INPUT, "Комментарий"))
    s.if_count(filled(s, "Файлы"), False)
    s.notify("⚠️ Файл не загрузился. Telegram: ", s.dictval(V("Ответ_TG"), "description"))
    s.stop()
    s.end()
    s.textvar("Приложение", "Файл")
    s.end()
    s.end()
    s.end()

    s.if_count(filled(s, "Комментарий"), False)
    s.textvar("Комментарий", "(без комментария)")
    s.end()
    s.textvar("Текст_команды", V("Комментарий"), "\n\n", V("Приложение"))
    github_dispatch(s, [("text", "text", (V("Текст_команды"),)),
                        ("text", "files", (V("Файлы"),)),
                        ("text", "source", "share"),
                        ("text", "input", (V("Типы"), " → ", V("Вид")))])  # для разбора в логе прогона
    return s


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    a = main_shortcut()
    b = share_shortcut()
    # имя файла = имя команды: с тем же именем iPhone предложит «Заменить»
    # иконка: main_color / main_glyph, share_color / share_glyph — имена из sclib.COLORS / GLYPHS
    save(a.build(color=COLORS[CFG.get("main_color", "blue")], glyph=GLYPHS[CFG.get("main_glyph", "person")]),
         os.path.join(out, CFG.get("main_name", "Assistant") + ".shortcut"))
    save(b.build(share=True, color=COLORS[CFG.get("share_color", "red")],
                 glyph=GLYPHS[CFG.get("share_glyph", "wand")]),
         os.path.join(out, CFG.get("share_name", "Ассистенту") + ".shortcut"))
    print(VERSION, "main:", len(a.actions), "actions; share:", len(b.actions), "actions")
