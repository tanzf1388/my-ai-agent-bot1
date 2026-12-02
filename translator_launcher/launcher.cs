// 翻譯工具啟動器：一個 exe 開 LunaTranslator（遊戲翻譯）、BallonsTranslator（漫畫翻譯），用 anime_sub.py 幫動畫做繁中字幕，或用 pdf_translate.py 翻 PDF。
// 編譯：C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /codepage:65001 /win32icon:translator.ico /target:winexe /out:翻譯工具.exe launcher.cs
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

class Launcher : Form
{
    static readonly string Home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
    // 找不到時讓使用者自己選，選過的路徑記在這裡
    static readonly string Saved = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "TranslatorLauncher");

    Launcher()
    {
        Text = "翻譯工具";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize = new Size(360, 360);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Microsoft JhengHei UI", 12);
        Add("遊戲翻譯（LunaTranslator）", 20, "luna", "LunaTranslator.exe", new[] {
            @"C:\LunaTranslator\LunaTranslator_x64\LunaTranslator.exe",
            Path.Combine(Home, @"Downloads\LunaTranslator\LunaTranslator_x64\LunaTranslator.exe") });
        Add("漫畫翻譯（BallonsTranslator）", 105, "ballons", "launch_win.bat", new[] {
            Path.Combine(Home, @"Downloads\BallonsTranslator\Ballonstranslator_win_minium\launch_win.bat"),
            @"C:\BallonsTranslator\Ballonstranslator_win_minium\launch_win.bat" });
        Add("動畫字幕（Whisper 聽寫＋翻譯）", 190, "anime", "anime_sub.py", new[] { @"C:\discord ai\anime_sub.py" }, AnimeArgs);
        Add("PDF 翻譯（保留排版）", 275, "pdf", "pdf_translate.py", new[] { @"C:\discord ai\pdf_translate.py" }, PdfArgs,
            @"C:\PDFTranslator\venv\Scripts\python.exe");
    }

    // 選影片、問要不要燒進畫面，回傳 python 參數；取消回傳 null
    static string AnimeArgs(string script)
    {
        var dlg = new OpenFileDialog { Title = "選擇要做字幕的動畫", Filter = "影片|*.mp4;*.mkv;*.webm;*.mov;*.avi;*.ts;*.m4v|所有檔案|*.*" };
        if (dlg.ShowDialog() != DialogResult.OK) return null;
        var burn = MessageBox.Show("除了 .srt 字幕檔，要不要另存一份字幕燒進畫面的 mp4？\n（燒錄要多花幾分鐘）", "動畫字幕",
            MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
        if (burn == DialogResult.Cancel) return null;
        return "\"" + script + "\" \"" + dlg.FileName + "\"" + (burn == DialogResult.Yes ? " --burn" : "");
    }

    static string PdfArgs(string script)
    {
        var dlg = new OpenFileDialog { Title = "選擇要翻譯的 PDF（原文預設英文）", Filter = "PDF|*.pdf" };
        return dlg.ShowDialog() == DialogResult.OK ? "\"" + script + "\" \"" + dlg.FileName + "\"" : null;
    }

    void Add(string label, int top, string key, string file, string[] candidates, Func<string, string> args = null, string exe = "python")
    {
        var b = new Button { Text = label, Left = 20, Top = top, Width = 320, Height = 65 };
        b.Click += (s, e) => Run(key, file, candidates, args, exe);
        Controls.Add(b);
    }

    void Run(string key, string file, string[] candidates, Func<string, string> args, string exe)
    {
        string savedFile = Path.Combine(Saved, key + ".txt");
        string path = File.Exists(savedFile) ? File.ReadAllText(savedFile).Trim() : null;
        if (path == null || !File.Exists(path))
            path = Array.Find(candidates, File.Exists);
        if (path == null)
        {
            var dlg = new OpenFileDialog { Title = "找不到 " + file + "，請手動選擇", Filter = file + "|" + file };
            if (dlg.ShowDialog() != DialogResult.OK) return;
            path = dlg.FileName;
            Directory.CreateDirectory(Saved);
            File.WriteAllText(savedFile, path);
        }
        if (args == null)
        {
            Process.Start(new ProcessStartInfo(path) { WorkingDirectory = Path.GetDirectoryName(path), UseShellExecute = true });
            return;
        }
        string a = args(path);
        if (a == null) return;
        try   // 開一個主控台視窗顯示進度，做完會停住讓你看結果
        {
            Process.Start(new ProcessStartInfo(exe, a) { WorkingDirectory = Path.GetDirectoryName(path), UseShellExecute = false });
        }
        catch (Exception ex)
        {
            MessageBox.Show("找不到 " + exe + "：" + ex.Message, "翻譯工具");
        }
    }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.Run(new Launcher());
    }
}
