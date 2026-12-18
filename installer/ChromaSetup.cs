using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Chroma NCERT Setup")]
[assembly: AssemblyProduct("Chroma NCERT Installer")]
[assembly: AssemblyCompany("Chroma NCERT")]
[assembly: AssemblyVersion("1.0.0.0")]

namespace ChromaNcertSetup
{
    public class SetupForm : Form
    {
        private readonly string _appVersion;
        private TextBox _pathBox;
        private Button _browseBtn;
        private CheckBox _chkDesktop;
        private CheckBox _chkStartMenu;
        private CheckBox _chkLaunch;
        private ProgressBar _progress;
        private Label _statusLbl;
        private Button _installBtn;
        private Button _cancelBtn;
        private bool _installing;

        public SetupForm()
        {
            _appVersion = ReadEmbeddedVersion();
            Text = "Chroma NCERT Setup v" + _appVersion;
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            ClientSize = new Size(520, 390);
            BackColor = Color.FromArgb(11, 16, 30);
            ForeColor = Color.FromArgb(241, 245, 249);
            Font = new Font("Segoe UI", 9.5f, FontStyle.Regular);

            try
            {
                using (Stream icoStream = GetResource("ChromaIcon.ico"))
                {
                    if (icoStream != null) Icon = new Icon(icoStream);
                }
            }
            catch { }

            BuildUi();
        }

        private static Stream GetResource(string name)
        {
            return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        }

        private static string ReadEmbeddedVersion()
        {
            try
            {
                using (Stream s = GetResource("ChromaVersion.json"))
                {
                    if (s == null) return "1.0.0";
                    using (var r = new StreamReader(s))
                    {
                        string txt = r.ReadToEnd();
                        Match m = Regex.Match(txt, "\"version\"\\s*:\\s*\"([^\"]+)\"");
                        if (m.Success) return m.Groups[1].Value;
                    }
                }
            }
            catch { }
            return "1.0.0";
        }

        private void BuildUi()
        {
            Panel header = new Panel
            {
                Location = new Point(0, 0),
                Size = new Size(520, 106),
                BackColor = Color.FromArgb(18, 25, 43)
            };

            PictureBox logo = new PictureBox
            {
                Location = new Point(22, 18),
                Size = new Size(68, 68),
                SizeMode = PictureBoxSizeMode.Zoom,
                BackColor = Color.Transparent
            };
            try
            {
                using (Stream imgS = GetResource("ChromaLogo.png"))
                {
                    if (imgS != null) logo.Image = Image.FromStream(imgS);
                }
            }
            catch { }
            header.Controls.Add(logo);

            Label title = new Label
            {
                Text = "Chroma NCERT",
                Location = new Point(106, 20),
                Size = new Size(380, 30),
                Font = new Font("Segoe UI", 16f, FontStyle.Bold),
                ForeColor = Color.FromArgb(0, 210, 255)
            };
            header.Controls.Add(title);

            Label subtitle = new Label
            {
                Text = "AI NCERT PDF Highlighter, Studio & Self-Updating Bookshelf  •  v" + _appVersion,
                Location = new Point(108, 54),
                Size = new Size(390, 22),
                Font = new Font("Segoe UI", 9f, FontStyle.Regular),
                ForeColor = Color.FromArgb(148, 163, 184)
            };
            header.Controls.Add(subtitle);

            Panel divider = new Panel
            {
                Location = new Point(0, 105),
                Size = new Size(520, 1),
                BackColor = Color.FromArgb(40, 255, 255, 255)
            };
            header.Controls.Add(divider);
            Controls.Add(header);

            Label pathLbl = new Label
            {
                Text = "Install Location (allows automatic updates without admin prompts):",
                Location = new Point(24, 126),
                Size = new Size(470, 20),
                ForeColor = Color.FromArgb(203, 213, 225)
            };
            Controls.Add(pathLbl);

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "ChromaNCERT"
            );

            _pathBox = new TextBox
            {
                Text = defaultDir,
                Location = new Point(24, 150),
                Size = new Size(382, 26),
                BackColor = Color.FromArgb(20, 29, 49),
                ForeColor = Color.White,
                BorderStyle = BorderStyle.FixedSingle
            };
            Controls.Add(_pathBox);

            _browseBtn = new Button
            {
                Text = "Browse...",
                Location = new Point(414, 149),
                Size = new Size(82, 27),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(28, 38, 62),
                ForeColor = Color.White,
                Cursor = Cursors.Hand
            };
            _browseBtn.FlatAppearance.BorderColor = Color.FromArgb(65, 255, 255, 255);
            _browseBtn.Click += (s, e) =>
            {
                using (var dlg = new FolderBrowserDialog())
                {
                    dlg.SelectedPath = _pathBox.Text;
                    dlg.Description = "Choose install folder for Chroma NCERT";
                    if (dlg.ShowDialog(this) == DialogResult.OK && !string.IsNullOrWhiteSpace(dlg.SelectedPath))
                    {
                        _pathBox.Text = dlg.SelectedPath.TrimEnd('\\');
                        if (!Path.GetFileName(_pathBox.Text).Equals("ChromaNCERT", StringComparison.OrdinalIgnoreCase))
                        {
                            _pathBox.Text = Path.Combine(_pathBox.Text, "ChromaNCERT");
                        }
                    }
                }
            };
            Controls.Add(_browseBtn);

            _chkDesktop = new CheckBox
            {
                Text = "Create Desktop shortcut",
                Checked = true,
                Location = new Point(24, 192),
                Size = new Size(220, 22),
                ForeColor = Color.FromArgb(226, 232, 240)
            };
            _chkStartMenu = new CheckBox
            {
                Text = "Create Start Menu shortcut",
                Checked = true,
                Location = new Point(255, 192),
                Size = new Size(230, 22),
                ForeColor = Color.FromArgb(226, 232, 240)
            };
            _chkLaunch = new CheckBox
            {
                Text = "Launch Chroma NCERT right after installation",
                Checked = true,
                Location = new Point(24, 220),
                Size = new Size(440, 22),
                ForeColor = Color.FromArgb(0, 210, 255)
            };
            Controls.Add(_chkDesktop);
            Controls.Add(_chkStartMenu);
            Controls.Add(_chkLaunch);

            _statusLbl = new Label
            {
                Text = "Ready to install Chroma NCERT v" + _appVersion + ". Existing study books stay safe.",
                Location = new Point(24, 264),
                Size = new Size(472, 20),
                Font = new Font("Segoe UI", 8.8f),
                ForeColor = Color.FromArgb(148, 163, 184)
            };
            Controls.Add(_statusLbl);

            _progress = new ProgressBar
            {
                Location = new Point(24, 290),
                Size = new Size(472, 18),
                Minimum = 0,
                Maximum = 100,
                Value = 0,
                Style = ProgressBarStyle.Continuous
            };
            Controls.Add(_progress);

            _cancelBtn = new Button
            {
                Text = "Close",
                Location = new Point(298, 332),
                Size = new Size(88, 34),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(28, 38, 62),
                ForeColor = Color.FromArgb(203, 213, 225),
                Cursor = Cursors.Hand
            };
            _cancelBtn.FlatAppearance.BorderColor = Color.FromArgb(65, 255, 255, 255);
            _cancelBtn.Click += (s, e) => { if (!_installing) Close(); };
            Controls.Add(_cancelBtn);

            _installBtn = new Button
            {
                Text = "Install Now",
                Location = new Point(394, 332),
                Size = new Size(102, 34),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(0, 210, 255),
                ForeColor = Color.FromArgb(6, 19, 31),
                Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
                Cursor = Cursors.Hand
            };
            _installBtn.FlatAppearance.BorderSize = 0;
            _installBtn.Click += (s, e) => StartInstall();
            Controls.Add(_installBtn);
        }

        private void SetProgress(int pct, string msg)
        {
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => SetProgress(pct, msg)));
                return;
            }
            _progress.Value = Math.Max(0, Math.Min(100, pct));
            _statusLbl.Text = msg;
        }

        private void StartInstall()
        {
            if (_installing) return;
            string targetDir = _pathBox.Text.Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show(this, "Please select an install directory.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _installing = true;
            _installBtn.Enabled = false;
            _browseBtn.Enabled = false;
            _pathBox.Enabled = false;
            _cancelBtn.Enabled = false;

            bool makeDesktop = _chkDesktop.Checked;
            bool makeStartMenu = _chkStartMenu.Checked;
            bool launchAfter = _chkLaunch.Checked;

            new Thread(() =>
            {
                try
                {
                    SetProgress(5, "Preparing install folder...");
                    foreach (Process p in Process.GetProcessesByName("Chroma NCERT"))
                    {
                        try
                        {
                            p.Kill();
                            p.WaitForExit(3000);
                        }
                        catch { }
                    }

                    Directory.CreateDirectory(targetDir);
                    string exePath = Path.Combine(targetDir, "Chroma NCERT.exe");
                    string tmpExe = exePath + ".tmp";
                    string icoPath = Path.Combine(targetDir, "app_icon.ico");
                    string verPath = Path.Combine(targetDir, "version.json");
                    string uninstallCmd = Path.Combine(targetDir, "Uninstall Chroma NCERT.cmd");

                    SetProgress(12, "Extracting Chroma NCERT application...");
                    using (Stream gzSrc = GetResource("ChromaPayload.gz"))
                    {
                        if (gzSrc == null) throw new Exception("Embedded installer payload is missing.");
                        long totalSrc = gzSrc.CanSeek ? gzSrc.Length : 1;
                        using (var gz = new GZipStream(gzSrc, CompressionMode.Decompress))
                        using (var outFile = File.Create(tmpExe))
                        {
                            byte[] buf = new byte[131072];
                            int read;
                            int pct = 12;
                            while ((read = gz.Read(buf, 0, buf.Length)) > 0)
                            {
                                outFile.Write(buf, 0, read);
                                if (gzSrc.CanSeek && totalSrc > 0)
                                {
                                    int nextPct = 12 + (int)((gzSrc.Position * 72L) / totalSrc);
                                    if (nextPct > pct)
                                    {
                                        pct = nextPct;
                                        SetProgress(pct, "Installing Chroma NCERT v" + _appVersion + "...");
                                    }
                                }
                            }
                        }
                    }

                    SetProgress(86, "Finalizing files...");
                    if (File.Exists(exePath)) File.Delete(exePath);
                    File.Move(tmpExe, exePath);

                    using (Stream icoS = GetResource("ChromaIcon.ico"))
                    using (var f = File.Create(icoPath))
                    {
                        if (icoS != null) icoS.CopyTo(f);
                    }
                    using (Stream verS = GetResource("ChromaVersion.json"))
                    using (var f = File.Create(verPath))
                    {
                        if (verS != null) verS.CopyTo(f);
                    }

                    WriteUninstaller(uninstallCmd, targetDir);
                    RegisterUninstallEntry(exePath, icoPath, targetDir, uninstallCmd);

                    SetProgress(92, "Creating shortcuts...");
                    string desktopLnk = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                        "Chroma NCERT.lnk"
                    );
                    string startDir = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                        "Programs",
                        "Chroma NCERT"
                    );
                    string startLnk = Path.Combine(startDir, "Chroma NCERT.lnk");
                    string uninstLnk = Path.Combine(startDir, "Uninstall Chroma NCERT.lnk");

                    if (makeDesktop)
                    {
                        CreateShortcut(desktopLnk, exePath, targetDir, icoPath, "Chroma NCERT - AI PDF Highlighter");
                    }
                    if (makeStartMenu)
                    {
                        Directory.CreateDirectory(startDir);
                        CreateShortcut(startLnk, exePath, targetDir, icoPath, "Chroma NCERT - AI PDF Highlighter");
                        CreateShortcut(uninstLnk, uninstallCmd, targetDir, icoPath, "Uninstall Chroma NCERT");
                    }

                    SetProgress(100, "Installed Chroma NCERT v" + _appVersion + " successfully!");
                    if (launchAfter)
                    {
                        Process.Start(new ProcessStartInfo(exePath) { WorkingDirectory = targetDir, UseShellExecute = true });
                    }

            BeginInvoke(new Action(() =>
            {
                _installing = false;
                if (launchAfter)
                {
                    Close();
                }
                else
                {
                    _installBtn.Text = "Finish";
                    _cancelBtn.Enabled = true;
                    MessageBox.Show(this, "Chroma NCERT v" + _appVersion + " has been installed to:\n" + targetDir, Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
                    Close();
                }
            }));
                }
                catch (Exception ex)
                {
                    BeginInvoke(new Action(() =>
                    {
                        _installing = false;
                        _installBtn.Enabled = true;
                        _browseBtn.Enabled = true;
                        _pathBox.Enabled = true;
                        _cancelBtn.Enabled = true;
                        _statusLbl.Text = "Installation failed: " + ex.Message;
                        MessageBox.Show(this, "Installation error:\n" + ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                    }));
                }
            })
            { IsBackground = true }.Start();
        }

        private static void CreateShortcut(string lnkPath, string targetPath, string workDir, string iconPath, string desc)
        {
            try
            {
                Type shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType == null) return;
                object shell = Activator.CreateInstance(shellType);
                object sc = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
                Type scType = sc.GetType();
                scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { targetPath });
                scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { workDir });
                scType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { iconPath + ",0" });
                scType.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { desc });
                scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
            }
            catch { }
        }

        private void RegisterUninstallEntry(string exePath, string icoPath, string installDir, string uninstallCmd)
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\ChromaNCERT"))
                {
                    if (key == null) return;
                    key.SetValue("DisplayName", "Chroma NCERT");
                    key.SetValue("DisplayVersion", _appVersion);
                    key.SetValue("Publisher", "Chroma NCERT");
                    key.SetValue("DisplayIcon", icoPath);
                    key.SetValue("InstallLocation", installDir);
                    key.SetValue("UninstallString", "\"" + uninstallCmd + "\"");
                    key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                }
            }
            catch { }
        }

        private static void WriteUninstaller(string uninstallCmd, string installDir)
        {
            string desktopLnk = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                "Chroma NCERT.lnk"
            );
            string startDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                "Programs",
                "Chroma NCERT"
            );
            string psDirEsc = installDir.Replace("'", "''");
            string script = "@echo off\r\n"
                + "title Uninstall Chroma NCERT\r\n"
                + "taskkill /F /IM \"Chroma NCERT.exe\" >nul 2>&1\r\n"
                + "timeout /t 1 /nobreak >nul\r\n"
                + "del /f /q \"" + desktopLnk + "\" >nul 2>&1\r\n"
                + "rmdir /s /q \"" + startDir + "\" >nul 2>&1\r\n"
                + "reg delete \"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ChromaNCERT\" /f >nul 2>&1\r\n"
                + "echo Chroma NCERT program files removed. Your saved study books remain in %USERPROFILE%\\.chroma_ncert_library.\r\n"
                + "cd /d \"%TEMP%\"\r\n"
                + "start \"\" /B powershell -NoProfile -WindowStyle Hidden -Command \"Start-Sleep 2; Remove-Item -LiteralPath '" + psDirEsc + "' -Recurse -Force -ErrorAction SilentlyContinue\"\r\n"
                + "pause\r\n";
            File.WriteAllText(uninstallCmd, script);
        }

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        public static void RunSilentInstall(string targetDir, bool shortcuts)
        {
            Directory.CreateDirectory(targetDir);
            string exePath = Path.Combine(targetDir, "Chroma NCERT.exe");
            string tmpExe = exePath + ".tmp";
            string icoPath = Path.Combine(targetDir, "app_icon.ico");
            string verPath = Path.Combine(targetDir, "version.json");
            string uninstallCmd = Path.Combine(targetDir, "Uninstall Chroma NCERT.cmd");

            using (Stream gzSrc = GetResource("ChromaPayload.gz"))
            {
                if (gzSrc == null) throw new Exception("Embedded installer payload is missing.");
                using (var gz = new GZipStream(gzSrc, CompressionMode.Decompress))
                using (var outFile = File.Create(tmpExe))
                {
                    gz.CopyTo(outFile);
                }
            }
            if (File.Exists(exePath)) File.Delete(exePath);
            File.Move(tmpExe, exePath);
            using (Stream icoS = GetResource("ChromaIcon.ico"))
            using (var f = File.Create(icoPath)) { if (icoS != null) icoS.CopyTo(f); }
            using (Stream verS = GetResource("ChromaVersion.json"))
            using (var f = File.Create(verPath)) { if (verS != null) verS.CopyTo(f); }
            WriteUninstaller(uninstallCmd, targetDir);
            if (shortcuts)
            {
                string desktopLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Chroma NCERT.lnk");
                string startDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu), "Programs", "Chroma NCERT");
                CreateShortcut(desktopLnk, exePath, targetDir, icoPath, "Chroma NCERT - AI PDF Highlighter");
                Directory.CreateDirectory(startDir);
                CreateShortcut(Path.Combine(startDir, "Chroma NCERT.lnk"), exePath, targetDir, icoPath, "Chroma NCERT - AI PDF Highlighter");
            }
        }

        [STAThread]
        public static void Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            bool silent = false;
            bool noShortcuts = false;
            string silentDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ChromaNCERT");
            foreach (string a in args ?? new string[0])
            {
                if (a.Equals("--silent", StringComparison.OrdinalIgnoreCase) || a.Equals("/S", StringComparison.OrdinalIgnoreCase))
                    silent = true;
                else if (a.Equals("--no-shortcuts", StringComparison.OrdinalIgnoreCase))
                    noShortcuts = true;
                else if (a.StartsWith("--dir=", StringComparison.OrdinalIgnoreCase))
                    silentDir = a.Substring(6).Trim('"');
                else if (a.StartsWith("/D=", StringComparison.OrdinalIgnoreCase))
                    silentDir = a.Substring(3).Trim('"');
            }
            if (silent)
            {
                RunSilentInstall(silentDir, !noShortcuts);
                return;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
        }
    }
}
