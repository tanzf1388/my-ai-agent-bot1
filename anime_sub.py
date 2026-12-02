"""動畫字幕：影片 → Whisper（本機 CPU）聽語音 → 翻成台灣繁中 → 影片旁的「同名.zh-TW.srt」，可選擇把字幕燒進影片。
桌面「翻譯工具」與 Bot 的 !sub 共用。單獨使用：python anime_sub.py 影片檔 [--burn] [--lang ja]"""
import os
import re
import sys
import json
import time
import subprocess
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
BATCH = 40   # 每次送去翻譯的句數
_whisper = None


def local_model() -> str:
    """跟 Bot 用同一個本機模型；Bot 的 GPU 守護暫停中（遊戲佔用顯示卡）回傳空字串，改用 Google。"""
    try:
        with open(os.path.join(HERE, "gpu_state.json"), encoding="utf-8") as f:
            if json.load(f).get("paused"):
                return ""
        with open(os.path.join(HERE, "auto_model.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def transcribe(path: str, lang: str = "ja", log=print) -> list:
    """回傳 [(開始秒, 結束秒, 原文)]。"""
    global _whisper
    if _whisper is None:
        log("載入 Whisper 模型…")
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(os.environ.get("WHISPER_MODEL", "large-v3-turbo"), device="cpu", compute_type="int8",
                                cpu_threads=os.cpu_count() or 4)
    import numpy as np   # 用 ffmpeg 解音軌：faster-whisper 內建的解碼跟電腦上的 PyAV 版本不合
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True, creationflags=0x08000000 if os.name == "nt" else 0).stdout
    segs, info = _whisper.transcribe(np.frombuffer(pcm, np.float32), language=lang or None, vad_filter=True)
    out = []
    for s in segs:
        if s.text.strip() and s.no_speech_prob < 0.6:
            out.append((s.start, s.end, s.text.strip()))
            log(f"聽寫 {s.end / 60:5.1f} / {info.duration / 60:.1f} 分：{s.text.strip()}")
    return out


def google_translate(lines: list, lang: str) -> list:
    for wait in (5, 20, 60, 0):   # 免費端點偶爾回 429（太頻繁），等一下再試
        r = requests.post("https://translate.googleapis.com/translate_a/single", timeout=60,
                          params={"client": "gtx", "sl": lang or "auto", "tl": "zh-TW", "dt": "t"}, data={"q": "\n".join(lines)})
        if r.status_code != 429 or not wait:
            break
        time.sleep(wait)
    r.raise_for_status()
    out = "".join(p[0] for p in r.json()[0] if p[0]).split("\n")
    return out if len(out) == len(lines) else [google_translate([l], lang)[0] for l in lines]   # 行數對不上就逐句翻


def ask_llm(prompt: str, model: str) -> str:
    r = requests.post(f"{OLLAMA}/api/chat", timeout=900, json={
        "model": model, "stream": False, "think": False, "options": {"temperature": 0.2},
        "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    return r.json()["message"]["content"]


def numbered(rows) -> str:
    return "\n".join(f"{i + 1}|{'｜'.join(r) if isinstance(r, tuple) else r}" for i, r in enumerate(rows))


def parse_numbered(text: str, n: int) -> list:
    got = dict(re.findall(r"^\s*(\d+)\s*[|｜]\s*(.*)$", text, re.M))
    return [got.get(str(i + 1), "").strip() for i in range(n)]


def gloss_text(gloss: dict) -> str:
    return ("固定譯名（一定要照用）：" + "、".join(f"{k}={v}" for k, v in gloss.items()) + "\n") if gloss else ""


def llm_translate(lines: list, model: str, gloss: dict) -> list:
    prompt = ("以下是動畫的對白字幕，每行「編號|原文」。請翻成自然的台灣繁體中文口語，人名音譯前後一致。\n" + gloss_text(gloss) +
              "每行輸出「編號|譯文」，行數與編號不變，不要任何說明：\n" + numbered(lines))
    return parse_numbered(ask_llm(prompt, model), len(lines))


def llm_review(lines: list, tr: list, model: str, gloss: dict):
    """AI 自己檢查一遍：補漏翻、統一人名、改不通順的句子；順便整理出人名／術語對照。回傳 (修正後譯文, 新術語)。"""
    prompt = ("你是字幕校對。下面每行是「編號|原文｜目前譯文」。請檢查漏翻、錯譯、人名或稱呼前後不一致、不像台灣口語的地方並直接改好；"
              "沒問題的照抄。\n" + gloss_text(gloss) +
              "先輸出每行「編號|最終譯文」，最後另起幾行輸出出現過的人名、地名、專有名詞，格式「術語|原文=譯文」，沒有就不用寫：\n"
              + numbered(list(zip(lines, tr))))
    out = ask_llm(prompt, model)
    fixed = [f or t for f, t in zip(parse_numbered(out, len(lines)), tr)]
    terms = dict((a.strip(), b.strip()) for a, b in re.findall(r"^\s*[^|｜\d\s][^|｜\n]{0,5}[|｜]\s*([^=\n]+?)\s*=\s*(.+)$", out, re.M) if a.strip())
    return fixed, terms


# ---- 翻譯記憶：翻過的句子直接沿用；使用者改過的譯法優先 ----
TM_PATH = os.path.join(HERE, "translation_memory.json")
GLOSS_NAME = "翻譯詞彙表.txt"   # 放在影片資料夾，一行一個「原文=譯文」，使用者可以自己改


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def tm_load() -> dict:
    try:
        with open(TM_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def tm_save(tm: dict):
    with open(TM_PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(tm, f, ensure_ascii=False)
    os.replace(TM_PATH + ".tmp", TM_PATH)


def gloss_load(folder: str) -> dict:
    try:
        with open(os.path.join(folder, GLOSS_NAME), encoding="utf-8-sig") as f:
            return dict(l.strip().split("=", 1) for l in f if "=" in l)
    except OSError:
        return {}


def gloss_add(folder: str, terms: dict):
    old = gloss_load(folder)
    new = {k: v for k, v in terms.items() if k not in old}
    if new:
        with open(os.path.join(folder, GLOSS_NAME), "a", encoding="utf-8") as f:
            f.write("".join(f"{k}={v}\n" for k, v in new.items()))


def wiki_gloss(folder: str, query: str, log=print) -> int:
    """從維基百科（CC BY-SA，可自由引用）抓作品的台灣譯名：中文條目寫成「芙莉蓮（フリーレン，…）」的人名/地名/術語。
    每個資料夾只抓一次（詞彙表裡留一行「# 維基百科：條目」當記號）。"""
    try:
        with open(os.path.join(folder, GLOSS_NAME), encoding="utf-8-sig") as f:
            if "# 維基百科" in f.read():
                return 0
    except OSError:
        pass
    q = re.sub(r"\[.*?\]|\(.*?\)|【.*?】|S\d+E\d+|第?\s*\d+\s*[話话集]|[-_ ]+\d{1,3}(v\d)?\b|\b(1080|720|480)p\b", " ", query)
    q = re.sub(r"[._\s]+", " ", q).strip(" -")
    if len(q) < 2:
        return 0
    api = lambda host, **p: requests.get(f"https://{host}/w/api.php", params={"format": "json", **p}, timeout=20,
                                         headers={"User-Agent": "anime-sub-glossary/1.0"}).json()
    try:
        hits = [h for h in api("www.wikidata.org", action="wbsearchentities", search=q, language="ja", uselang="ja",
                               limit=5, type="item").get("search", [])
                if re.search(r"アニメ|漫画|マンガ|小説|ゲーム|anime|manga|novel|series", h.get("description", ""), re.I)]
        if not hits:
            return 0
        ents = api("www.wikidata.org", action="wbgetentities", ids="|".join(h["id"] for h in hits), props="sitelinks",
                   sitefilter="zhwiki")["entities"]
        page = next((ents[h["id"]]["sitelinks"]["zhwiki"]["title"] for h in hits if ents[h["id"]].get("sitelinks", {}).get("zhwiki")), None)
        if not page:
            return 0
        pages, terms = [page], {}
        for t in pages:   # 主條目＋角色列表
            r = api("zh.wikipedia.org", action="parse", page=t, prop="text|links", variant="zh-tw", redirects=1)["parse"]
            if t == page:
                pages += [l["*"] for l in r["links"] if re.search("角色列表|登場人物|人物列表", l["*"])][:2]
            text = re.sub(r"<[^>]+>", "", r["text"]["*"]).replace("&#160;", " ")
            for zh, ja in re.findall(r"([一-鿿·・]{1,12})（(?:日語：)?([぀-ヿー・一-鿿]{2,20})[，,）]", text):
                # 只出現一次的多半是頁尾導覽框裡的別部作品，不收
                if zh != ja and re.search(r"[぀-ヿ]", ja) and text.count(zh) >= 3:
                    terms.setdefault(ja, zh)
    except Exception as e:
        log(f"⚠️ 維基百科譯名查詢失敗，略過：{e}")
        return 0
    zh_n = {}
    for zh in terms.values():
        zh_n[zh] = zh_n.get(zh, 0) + 1
    terms = {ja: zh for ja, zh in terms.items() if zh_n[zh] == 1}   # 「魔法（ゾルトラーク）」這種通稱對到很多原文的不是譯名
    gloss_add(folder, terms)
    with open(os.path.join(folder, GLOSS_NAME), "a", encoding="utf-8") as f:
        f.write(f"# 維基百科：{page}（CC BY-SA）\n")
    log(f"🌐 從維基百科「{page}」取得 {len(terms)} 個官方台灣譯名")
    return len(terms)


def read_srt_texts(path: str) -> list:
    with open(path, encoding="utf-8-sig") as f:
        blocks = [b.split("\n") for b in re.split(r"\n\s*\n", f.read().strip())]
    return ["\n".join(b[2:]).strip() for b in blocks if len(b) >= 3]


def learn_edits(folder: str, tm: dict, log=print) -> int:
    """資料夾裡做過的字幕，若使用者手動改過某句，就把改過的譯法記下來（之後一律照用）。"""
    n = 0
    for side in (os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".zh-TW.srt.json")):
        srt = side[:-5]
        try:
            with open(side, encoding="utf-8") as f:
                rows = json.load(f)
            cur = read_srt_texts(srt)
        except (OSError, ValueError):
            continue
        if len(cur) != len(rows):
            continue
        for row, c in zip(rows, cur):
            if c and c != row["mt"]:
                tm[norm(row["src"])] = {"t": c, "user": True}
                row["mt"] = c
                n += 1
        with open(side, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
    if n:
        log(f"📚 從你改過的字幕學到 {n} 句譯法")
    return n


def translate(lines: list, lang: str = "ja", log=print, folder: str = None) -> list:
    tm, model = tm_load(), local_model()
    gloss = gloss_load(folder) if folder else {}
    if folder:
        learn_edits(folder, tm, log)
    out = [(tm.get(norm(l)) or {}).get("t", "") for l in lines]
    todo = [i for i, t in enumerate(out) if not t]
    log(f"翻譯中（{'本機 ' + model if model else 'Google'}），共 {len(lines)} 句，其中 {len(lines) - len(todo)} 句沿用翻譯記憶…")
    for k in range(0, len(todo), BATCH):
        idx = todo[k:k + BATCH]
        part = [lines[i] for i in idx]
        try:
            tr = llm_translate(part, model, gloss) if model else google_translate(part, lang)
            if model and sum(not t for t in tr) > len(part) // 4:   # 本機模型漏太多句：這批改用 Google
                tr = google_translate(part, lang)
        except Exception as e:
            log(f"⚠️ 翻譯失敗，改用 Google：{e}")
            try:
                tr = google_translate(part, lang)
            except Exception as e:
                log(f"⚠️ Google 也失敗，這 {len(part)} 句保留原文：{e}")
                tr = [""] * len(part)
        for i, t in zip(idx, tr):
            out[i] = t
        log(f"翻譯 {min(k + BATCH, len(todo))} / {len(todo)}")
    if model:   # 第二輪：AI 自己校對整份（含沿用的句子，才能統一前後譯名），使用者改過的句子不動
        for k in range(0, len(lines), BATCH):
            try:
                fixed, terms = llm_review(lines[k:k + BATCH], [t or o for t, o in zip(out[k:k + BATCH], lines[k:k + BATCH])],
                                          model, gloss)
            except Exception as e:
                log(f"⚠️ 校對失敗，保留初稿：{e}")
                continue
            for i, f in enumerate(fixed, k):
                if not (tm.get(norm(lines[i])) or {}).get("user"):
                    out[i] = f
            gloss = {**terms, **gloss}   # 已有的譯名優先
            if folder:
                gloss_add(folder, terms)
            log(f"校對 {min(k + BATCH, len(lines))} / {len(lines)}")
    try:
        from opencc import OpenCC
        conv = OpenCC("s2twp").convert   # 模型偶爾吐簡體
        out = [conv(t) for t in out]
    except ImportError:
        pass
    out = [t or o for t, o in zip(out, lines)]
    for l, t in zip(lines, out):
        if t != l and not (tm.get(norm(l)) or {}).get("user"):
            tm[norm(l)] = {"t": t}
    tm_save(tm)
    return out


def ts(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def make_subtitles(video: str, lang: str = "ja", burn: bool = False, log=print, title: str = ""):
    """回傳 (srt 路徑, 燒字幕的影片路徑或 None)。title 是作品名（查維基百科譯名用），沒給就從檔名猜。"""
    segs = transcribe(video, lang, log)
    if not segs:
        raise RuntimeError("影片裡沒有聽到對白")
    folder = os.path.dirname(os.path.abspath(video))
    wiki_gloss(folder, title or os.path.splitext(os.path.basename(video))[0], log)
    texts = translate([s[2] for s in segs], lang, log, folder)
    srt = os.path.splitext(video)[0] + ".zh-TW.srt"
    with open(srt, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, ((a, b, _), t) in enumerate(zip(segs, texts), 1)))
    with open(srt + ".json", "w", encoding="utf-8") as f:   # 記下機器譯文，之後比對就知道使用者改了哪幾句
        json.dump([{"src": s[2], "mt": t} for s, t in zip(segs, texts)], f, ensure_ascii=False)
    log(f"✅ 字幕完成：{srt}")
    if not burn:
        return srt, None
    out = os.path.splitext(video)[0] + ".zh-TW.mp4"
    tmp = os.path.join(os.path.dirname(srt), "_anime_sub_tmp.srt")   # subtitles 濾鏡吃不了含冒號、引號的路徑，複製成簡單檔名
    with open(srt, "rb") as a, open(tmp, "wb") as b:
        b.write(a.read())
    log("把字幕燒進影片中…")
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf",
                            "subtitles=_anime_sub_tmp.srt:force_style='FontName=Microsoft JhengHei,FontSize=22,Outline=2'",
                            "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-c:a", "copy", out],
                           cwd=os.path.dirname(srt), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode:
            raise RuntimeError("ffmpeg 失敗：" + r.stderr[-300:])
    finally:
        os.remove(tmp)
    log(f"✅ 影片完成：{out}")
    return srt, out


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video")
    p.add_argument("--burn", action="store_true", help="另存一份燒進字幕的 mp4")
    p.add_argument("--lang", default="ja", help="影片語言，例如 ja、en、ko")
    p.add_argument("--title", default="", help="作品名，用來查維基百科的官方譯名（預設從檔名猜）")
    a = p.parse_args()
    try:
        srt, vid = make_subtitles(a.video, a.lang, a.burn, title=a.title)
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", vid or srt])
    except Exception as e:
        print(f"❌ {e}")
    try:
        input("\n按 Enter 關閉…")   # 從桌面工具開的視窗做完先停住，讓使用者看結果
    except EOFError:
        pass
