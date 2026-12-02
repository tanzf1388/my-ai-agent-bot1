"""PDF 翻譯：用 pdf2zh（PDFMathTranslate）保留原排版翻成台灣繁中，輸出「原名-mono.pdf」（只有譯文）與「原名-dual.pdf」（原文譯文對照）。
桌面「翻譯工具」與 Bot 的 !pdf 共用；要用 pdf2zh 的 venv 執行：
C:\\PDFTranslator\\venv\\Scripts\\python.exe pdf_translate.py 檔案.pdf [--lang en]
跟動畫字幕一樣：用 Bot 的本機模型（GPU 守護暫停時改 Google），同一段文字翻過會直接沿用（pdf2zh 快取），
PDF 旁有「翻譯詞彙表.txt」（原文=譯文）就照表統一譯名。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anime_sub import OLLAMA, local_model, gloss_load  # noqa: E402
from pdf2zh import pdf2zh as cli  # noqa: E402
from pdf2zh.translator import OllamaTranslator  # noqa: E402


def _no_think(self, text):   # qwen3 預設會先「思考」，每段慢很多又可能被截斷，關掉
    self.options["num_predict"] = max(self.options["num_predict"], len(text) * 5)
    r = self.client.chat(model=self.model, messages=self.prompt(text, self.prompt_template), options=self.options, think=False)
    return self._remove_cot_content(r.message.content or "").strip()


OllamaTranslator.do_translate = _no_think


def translate_pdf(path: str, lang: str = "en") -> tuple:
    """回傳 (mono.pdf, dual.pdf) 路徑。"""
    folder, model = os.path.dirname(os.path.abspath(path)), local_model()
    gloss = gloss_load(folder)
    prompt = ("你是專業翻譯。把下面的文字翻成台灣繁體中文（台灣用語），只輸出譯文，不要加任何說明。"
              "{v1}、{v2} 這類公式記號原樣保留。\n"
              + ("固定譯名：" + "；".join(f"{a}={b}" for a, b in gloss.items()) + "\n" if gloss else "")
              + "\n${text}")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(prompt)
    os.environ["OLLAMA_HOST"] = OLLAMA
    print(f"翻譯中（{'本機 ' + model if model else 'Google'}）…", flush=True)
    with open(path, "rb") as src:
        original = src.read()   # pdf2zh 會把放在暫存資料夾裡的原檔刪掉，做完放回去
    try:
        cli.main([path, "-li", lang, "-lo", "zh-TW", "-o", folder, "--prompt", f.name,
                  "-s", f"ollama:{model}" if model else "google", "-t", "1" if model else "4"])
    finally:
        os.remove(f.name)
        if not os.path.exists(path):
            with open(path, "wb") as dst:
                dst.write(original)
    base = os.path.join(folder, os.path.splitext(os.path.basename(path))[0])
    return base + "-mono.pdf", base + "-dual.pdf"


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf")
    p.add_argument("--lang", default="en", help="原文語言：en / ja / ko / zh …")
    a = p.parse_args()
    mono, dual = translate_pdf(a.pdf, a.lang)
    print(f"✅ 完成：{mono}\n　　　{dual}")
    if sys.stdin and sys.stdin.isatty():
        try:
            input("\n按 Enter 關閉…")
        except EOFError:
            pass
