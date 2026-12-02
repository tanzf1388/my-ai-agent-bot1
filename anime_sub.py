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


def llm_translate(lines: list, model: str) -> list:
    numbered = "\n".join(f"{i + 1}|{l}" for i, l in enumerate(lines))
    prompt = ("以下是動畫的對白字幕，每行「編號|原文」。請翻成自然的台灣繁體中文口語，人名音譯一致，"
              "每行輸出「編號|譯文」，行數與編號不變，不要任何說明：\n" + numbered)
    r = requests.post(f"{OLLAMA}/api/chat", timeout=600, json={
        "model": model, "stream": False, "think": False, "options": {"temperature": 0.2},
        "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    got = dict(re.findall(r"^\s*(\d+)\s*[|｜]\s*(.*)$", r.json()["message"]["content"], re.M))
    return [got.get(str(i + 1), "").strip() for i in range(len(lines))]


def translate(lines: list, lang: str = "ja", log=print) -> list:
    model, out = local_model(), []
    log(f"翻譯中（{'本機 ' + model if model else 'Google'}），共 {len(lines)} 句…")
    for i in range(0, len(lines), BATCH):
        part = lines[i:i + BATCH]
        try:
            tr = llm_translate(part, model) if model else google_translate(part, lang)
            if model and sum(not t for t in tr) > len(part) // 4:   # 本機模型漏太多句：這批改用 Google
                tr = google_translate(part, lang)
        except Exception as e:
            log(f"⚠️ 翻譯失敗，改用 Google：{e}")
            try:
                tr = google_translate(part, lang)
            except Exception as e:
                log(f"⚠️ Google 也失敗，這 {len(part)} 句保留原文：{e}")
                tr = [""] * len(part)
        out += [t or o for t, o in zip(tr, part)]
        log(f"翻譯 {min(i + BATCH, len(lines))} / {len(lines)}")
    try:
        from opencc import OpenCC
        conv = OpenCC("s2twp").convert   # 模型偶爾吐簡體
        out = [conv(t) for t in out]
    except ImportError:
        pass
    return out


def ts(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def make_subtitles(video: str, lang: str = "ja", burn: bool = False, log=print):
    """回傳 (srt 路徑, 燒字幕的影片路徑或 None)。"""
    segs = transcribe(video, lang, log)
    if not segs:
        raise RuntimeError("影片裡沒有聽到對白")
    texts = translate([s[2] for s in segs], lang, log)
    srt = os.path.splitext(video)[0] + ".zh-TW.srt"
    with open(srt, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, ((a, b, _), t) in enumerate(zip(segs, texts), 1)))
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
    a = p.parse_args()
    try:
        srt, vid = make_subtitles(a.video, a.lang, a.burn)
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", vid or srt])
    except Exception as e:
        print(f"❌ {e}")
    try:
        input("\n按 Enter 關閉…")   # 從桌面工具開的視窗做完先停住，讓使用者看結果
    except EOFError:
        pass
