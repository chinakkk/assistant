"""Minimal builder for Apple Shortcuts (.shortcut plist) files."""
import plistlib
import uuid

OBJ = "￼"


def _u16(s):
    return len(s.encode("utf-16-le")) // 2


class Ref:
    pass


class V(Ref):
    def __init__(self, name):
        self.name = name

    def att(self):
        if self.name == "@input":
            return {"Type": "ExtensionInput"}
        if self.name == "@repeat":
            return {"Type": "Variable", "VariableName": "Repeat Item"}
        return {"Type": "Variable", "VariableName": self.name}


class O(Ref):
    def __init__(self, uid, name):
        self.uuid = uid
        self.name = name

    def att(self):
        return {"Type": "ActionOutput", "OutputUUID": self.uuid, "OutputName": self.name}


INPUT = V("@input")
REPEAT = V("@repeat")


def tstr(*parts):
    s, att = "", {}
    for p in parts:
        if isinstance(p, str):
            s += p
        else:
            att["{%d, 1}" % _u16(s)] = p.att()
            s += OBJ
    return {"Value": {"string": s, "attachmentsByRange": att},
            "WFSerializationType": "WFTextTokenString"}


def tatt(ref):
    return {"Value": ref.att(), "WFSerializationType": "WFTextTokenAttachment"}


def dfield(items):
    """items: list of (type, key, value). type: text|dict|file."""
    out = []
    for typ, key, val in items:
        if typ == "text":
            parts = val if isinstance(val, tuple) else (val,)
            out.append({"WFItemType": 0, "WFKey": tstr(key), "WFValue": tstr(*parts)})
        elif typ == "dict":
            out.append({"WFItemType": 1, "WFKey": tstr(key),
                        "WFValue": {"Value": dfield(val),
                                    "WFSerializationType": "WFDictionaryFieldValue"}})
        elif typ == "file":
            # Поле «Файл»: WFTokenAttachmentParameterState оборачивает WFTextTokenAttachment (как в экспорте «Команд»).
            out.append({"WFItemType": 5, "WFKey": tstr(key),
                        "WFValue": {"Value": tatt(val),
                                    "WFSerializationType": "WFTokenAttachmentParameterState"}})
        else:
            raise ValueError(typ)
    return {"Value": {"WFDictionaryFieldValueItems": out},
            "WFSerializationType": "WFDictionaryFieldValue"}


# Иконка команды: цвет (RGBA) и значок (код символа). Значения — как в shortcuts-js (src/meta/colors.ts, glyphs.ts).
COLORS = {"red": 0xFF4351FF, "dark_orange": 0xFD6631FF, "orange": 0xFE9949FF, "yellow": 0xFEC418FF,
          "green": 0xFFD426FF, "teal": 0x19BD03FF, "light_blue": 0x55DAE1FF, "blue": 0x1B9AF7FF,
          "dark_blue": 0x3871DEFF, "dark_purple": 0x7B72E9FF, "light_purple": 0xDB49D8FF, "pink": 0xED4694FF,
          "dark_gray": 0x000000FF, "gray": 0xB4B2A9FF, "blue_gray": 0xA9A9A9FF}
GLYPHS = {"wand": 0xE877, "person": 0xE999, "people": 0xE998}
COLOR_RED, GLYPH_WAND = COLORS["red"], GLYPHS["wand"]


class Shortcut:
    def __init__(self, version=""):
        self.version = version  # дописывается в каждое уведомление: видно, какая версия на iPhone
        self.actions = []
        self.stack = []

    def add(self, ident, params=None, out=None):
        uid = str(uuid.uuid4()).upper()
        p = dict(params or {})
        p["UUID"] = uid
        self.actions.append({"WFWorkflowActionIdentifier": "is.workflow.actions." + ident,
                             "WFWorkflowActionParameters": p})
        return O(uid, out or "Output")

    # ---- basic
    def text(self, *parts):
        return self.add("gettext", {"WFTextActionText": tstr(*parts)}, "Text")

    def setvar(self, name, src):
        self.add("setvariable", {"WFVariableName": name, "WFInput": tatt(src)})

    def textvar(self, name, *parts):
        self.setvar(name, self.text(*parts))

    def dictate(self, stop="On Tap"):
        """stop: "After Pause" — сама после паузы; "On Tap" — только по нажатию «Стоп»."""
        return self.add("dictatetext", {"WFSpeechLanguage": "ru-RU",
                                        "WFDictateTextStopListening": stop},
                        "Dictated Text")

    def lower(self, src):
        return self.add("text.changecase", {"text": tstr(src), "WFCaseType": "lowercase"},
                        "Updated Text")

    def match(self, src, pattern):
        return self.add("text.match", {"text": tstr(src), "WFMatchTextPattern": pattern,
                                       "WFMatchTextCaseSensitive": False}, "Matches")

    def replace(self, src, find, repl, regex):
        return self.add("text.replace", {"WFInput": tstr(src), "WFReplaceTextFind": find,
                                         "WFReplaceTextReplace": repl,
                                         "WFReplaceTextRegularExpression": regex,
                                         "WFReplaceTextCaseSensitive": False}, "Updated Text")

    def location(self):
        return self.add("getcurrentlocation", {}, "Current Location")

    def locprop(self, src, prop):
        return self.add("properties.locations", {"WFInput": tatt(src),
                                                 "WFContentItemPropertyName": prop}, prop)

    def request(self, url_parts, headers=None, body=None, body_type=None, file=None, method="POST"):
        p = {"WFURL": tstr(*url_parts), "WFHTTPMethod": method}
        if headers:
            p["ShowHeaders"] = True
            p["WFHTTPHeaders"] = dfield(headers)
        if body_type == "JSON":
            p["WFHTTPBodyType"] = "JSON"
            p["WFJSONValues"] = dfield(body)
        elif body_type == "Form":
            p["WFHTTPBodyType"] = "Form"
            p["WFFormValues"] = dfield(body)
        elif body_type == "File":
            p["WFHTTPBodyType"] = "File"
            p["WFRequestVariable"] = tatt(file)
        return self.add("downloadurl", p, "Contents of URL")

    def dictval(self, src, key):
        return self.add("getvalueforkey", {"WFInput": tatt(src), "WFDictionaryKey": key,
                                           "WFGetDictionaryValueType": "Value"},
                        "Dictionary Value")

    def dictpath(self, src, *keys):
        for k in keys:
            src = self.dictval(src, k)
        return src

    def item(self, src, spec, start=None, end=None):
        p = {"WFInput": tatt(src), "WFItemSpecifier": spec}
        if start is not None:
            p["WFItemRangeStart"] = start
            p["WFItemRangeEnd"] = end
        return self.add("getitemfromlist", p, "Item from List")

    def split(self, src, sep):
        return self.add("text.split", {"text": tstr(src), "WFTextSeparator": "Custom",
                                       "WFTextCustomSeparator": sep}, "Split Text")

    def urlencode(self, src):
        return self.add("urlencode", {"WFInput": tstr(src), "WFEncodeMode": "Encode"},
                        "URL Encoded Text")

    def notify(self, *parts):
        if self.version:
            parts = parts + (f" · {self.version}",)
        self.add("notification", {"WFNotificationActionBody": tstr(*parts),
                                  "WFNotificationActionSound": False})

    def openurl(self, src):
        self.add("openurl", {"WFInput": tatt(src), "Show-WFInput": True})

    def stop(self):
        self.add("exit")

    def search_local(self, query, near, radius_km):
        return self.add("searchlocalbusinesses", {"WFSearchQuery": tstr(query),
                                                  "WFInput": tatt(near),
                                                  "WFSearchRadius": radius_km},
                        "Local Businesses")

    def clipboard(self):
        return self.add("getclipboard", {}, "Clipboard")

    def item_type(self, src):
        return self.add("getitemtype", {"WFInput": tatt(src)}, "Type")

    def safari_url(self, src):
        return self.add("properties.safariwebpage", {"WFInput": tatt(src),
                                                     "WFContentItemPropertyName": "Page URL"}, "Page URL")

    def latest_screenshot(self):
        return self.add("getlastscreenshot", {"WFGetLatestPhotoCount": 1}, "Latest Screenshots")

    def latest_photo(self):
        return self.add("getlastphoto", {"WFGetLatestPhotoCount": 1,
                                         "WFGetLatestPhotosActionIncludeScreenshots": True},
                        "Latest Photos")

    def to_jpeg(self, src):
        return self.add("image.convert", {"WFInput": tatt(src), "WFImageFormat": "JPEG",
                                          "WFImageCompressionQuality": 0.9,
                                          "WFImagePreserveMetadata": False}, "Converted Image")

    def urls_from(self, src):
        return self.add("detect.link", {"WFInput": tatt(src)}, "URLs")

    def images_from(self, src):
        return self.add("detect.images", {"WFInput": tatt(src)}, "Images")

    def text_from(self, src):
        return self.add("detect.text", {"WFInput": tatt(src)}, "Text")

    def append(self, name, src):
        self.add("appendvariable", {"WFVariableName": name, "WFInput": tatt(src)})

    def combine(self, src):
        return self.add("text.combine", {"text": tatt(src), "WFTextSeparator": "New Lines"},
                        "Combined Text")

    def count(self, src):
        return self.add("count", {"Input": tatt(src), "WFCountType": "Items"}, "Count")

    def file_ext(self, src):
        return self.add("properties.files", {"WFInput": tatt(src),
                                             "WFContentItemPropertyName": "File Extension"},
                        "File Extension")

    # ---- control flow
    IS, IS_NOT, HAS, HAS_NOT = 4, 5, 100, 101

    def if_(self, src, cond, value=None):
        gid = str(uuid.uuid4()).upper()
        p = {"GroupingIdentifier": gid, "WFControlFlowMode": 0, "WFCondition": cond,
             "WFInput": {"Type": "Variable", "Variable": tatt(src)}}
        if value is not None:
            p["WFConditionalActionString"] = value
        self.add("conditional", p)
        self.stack.append(("conditional", gid))

    def else_(self):
        kind, gid = self.stack[-1]
        assert kind == "conditional"
        self.add("conditional", {"GroupingIdentifier": gid, "WFControlFlowMode": 1})

    def end(self):
        kind, gid = self.stack.pop()
        self.add(kind, {"GroupingIdentifier": gid, "WFControlFlowMode": 2})

    def if_count(self, src, nonzero=True):
        """«Если» по количеству: «Подсчитать» → текст → «является / не является» 0. Условия «имеет любое
        значение» (100/101) на iPhone ненадёжны: пустая команда с ними уходила в ветку карт."""
        n = self.text(self.count(src))
        self.if_(n, self.IS_NOT if nonzero else self.IS, "0")

    def repeat_each(self, src):
        gid = str(uuid.uuid4()).upper()
        self.add("repeat.each", {"GroupingIdentifier": gid, "WFControlFlowMode": 0,
                                 "WFInput": tatt(src)})
        self.stack.append(("repeat.each", gid))

    # ---- output
    def build(self, share=False, color=COLOR_RED, glyph=GLYPH_WAND):
        assert not self.stack, "unclosed blocks"
        d = {
            "WFWorkflowClientVersion": "2607.0.3",
            "WFWorkflowMinimumClientVersion": 900,
            "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": color,
                               "WFWorkflowIconGlyphNumber": glyph},
            "WFWorkflowImportQuestions": [],
            "WFWorkflowOutputContentItemClasses": [],
            "WFQuickActionSurfaces": [],
            "WFWorkflowHasOutputFallback": False,
            "WFWorkflowActions": self.actions,
        }
        if share:
            d["WFWorkflowTypes"] = ["ActionExtension"]
            d["WFWorkflowHasShortcutInputVariables"] = True
            d["WFWorkflowInputContentItemClasses"] = [
                "WFImageContentItem", "WFAVAssetContentItem", "WFGenericFileContentItem",
                "WFPDFContentItem", "WFURLContentItem", "WFSafariWebPageContentItem",
                "WFArticleContentItem", "WFStringContentItem", "WFRichTextContentItem"]
            d["WFWorkflowNoInputBehavior"] = {
                "Name": "WFWorkflowNoInputBehaviorShowError",
                "Parameters": {"Error": "Нечего отправлять: поделитесь фото, ссылкой, текстом или файлом"}}
        else:
            d["WFWorkflowTypes"] = []
            d["WFWorkflowHasShortcutInputVariables"] = False
            d["WFWorkflowInputContentItemClasses"] = []
        return d


def save(d, path):
    with open(path, "wb") as f:
        plistlib.dump(d, f, fmt=plistlib.FMT_BINARY)
