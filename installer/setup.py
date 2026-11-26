# -*- coding: utf-8 -*-
"""艾可慕远程台 IcomRemote 中文安装程序（Windows 7 SP1 ~ 11，x64）。

特性：
  * 图形向导（tkinter，无需管理员也可装到用户目录）
  * 可选安装路径（默认：管理员 → C:\Program Files\IcomRemote；普通用户 → %LOCALAPPDATA%\Programs\IcomRemote）
  * 桌面/开始菜单快捷方式可选；安装后可直接启动
  * 写入“程序和功能”卸载项，附带独立卸载程序
  * 命令行静默安装：setup.exe /S /DIR="D:\Apps\IcomRemote" [/NODESKTOP] [/NOSTARTMENU] [/LAUNCH]
  * 卸载入口：安装目录下的 Uninstall.exe（也支持 setup.exe --uninstall 转调）
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time

APP_NAME = "艾可慕远程台 IcomRemote"
APP_ID = "IcomRemote"
APP_VER = "1.7.11"
APP_EXE = "IcomRemote.exe"
PUBLISHER = "IcomRemote 开源项目"
UNINST_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\IcomRemote"

IS_WIN = sys.platform.startswith("win")


# ---------------------------------------------------------------- 平台工具
def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def enable_dpi_awareness():
    """高分屏下界面不发虚；Win7 没有 shcore.dll，直接跳过。"""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def default_install_dir():
    if is_admin():
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        return os.path.join(pf, APP_ID)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Programs", APP_ID)


def payload_dir():
    """PyInstaller onefile 解包目录，或源码运行时的同目录。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return base


def payload_zip():
    for name in ("payload.zip", "payload.zip".upper()):
        p = os.path.join(payload_dir(), name)
        if os.path.isfile(p):
            return p
    return None


def appdata_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_ID)


# ---------------------------------------------------------------- 快捷方式
def _ps_quote(path):
    return str(path).replace("'", "''")


def create_shortcut(lnk_path, target, args="", workdir="", icon=""):
    """用 WScript.Shell 建 .lnk；PowerShell 不可用时退化成 .cmd。"""
    try:
        os.makedirs(os.path.dirname(lnk_path), exist_ok=True)
    except Exception:
        return False
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
        "$s.TargetPath='{t}';"
        "$s.WorkingDirectory='{wd}';"
        "$s.Arguments='{a}';"
        "$s.IconLocation='{ic}';"
        "$s.Description='{d}';"
        "$s.Save()"
    ).format(lnk=_ps_quote(lnk_path), t=_ps_quote(target), wd=_ps_quote(workdir or os.path.dirname(target)),
             a=_ps_quote(args), ic=_ps_quote(icon or target), d=_ps_quote(APP_NAME))
    flags = 0x08000000 if IS_WIN else 0          # CREATE_NO_WINDOW
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=20)
        if r.returncode == 0 and os.path.isfile(lnk_path):
            return True
    except Exception:
        pass
    # 兜底：写一个 .cmd 启动器
    try:
        cmd_path = os.path.splitext(lnk_path)[0] + ".cmd"
        with open(cmd_path, "w", encoding="gbk") as f:
            f.write('@echo off\r\nstart "" "%s" %s\r\n' % (target, args))
        return False
    except Exception:
        return False


# ---------------------------------------------------------------- 注册表
def register_uninstall(install_dir):
    import winreg
    exe = os.path.join(install_dir, APP_EXE)
    uninst = os.path.join(install_dir, "Uninstall.exe")
    try:
        size = 0
        for root, _dirs, files in os.walk(install_dir):
            for fn in files:
                try:
                    size += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINST_KEY, 0, winreg.KEY_WRITE)
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VER)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, '"%s"' % uninst)
        winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, '"%s" /S' % uninst)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, max(1, size // 1024))
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 安装核心
def install(install_dir, do_desktop=True, do_startmenu=True, progress=None, log=print):
    """解包 + 快捷方式 + 注册表。返回 (成功, 消息)。"""
    install_dir = os.path.abspath(install_dir)
    zip_path = payload_zip()
    if not zip_path:
        return False, "安装包损坏：缺少 payload.zip"
    try:
        os.makedirs(install_dir, exist_ok=True)
        probe = os.path.join(install_dir, ".write_test")
        with open(probe, "wb") as f:
            f.write(b"ok")
        os.remove(probe)
    except PermissionError:
        return False, "没有写入权限，请换一个目录，或以管理员身份运行安装程序。"
    except Exception as e:
        return False, "无法创建安装目录：%s" % e

    import zipfile
    log("正在解压程序文件…")
    try:
        with zipfile.ZipFile(zip_path) as z:
            members = z.infolist()
            total = max(1, sum(m.file_size for m in members))
            done = 0
            for m in members:
                z.extract(m, install_dir)
                done += m.file_size
                if progress:
                    progress(min(99, int(done * 95 / total)), "正在解压：%s" % m.filename)
    except Exception as e:
        return False, "解压失败：%s" % e
    log("程序文件已就位")

    exe = os.path.join(install_dir, APP_EXE)
    if not os.path.isfile(exe):
        return False, "解压后找不到 %s" % APP_EXE
    if progress:
        progress(96, "正在创建快捷方式…")

    try:
        if do_desktop:
            desk = os.path.join(os.path.expanduser("~"), "Desktop")
            if not os.path.isdir(desk):
                desk = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
            create_shortcut(os.path.join(desk, APP_NAME + ".lnk"), exe, workdir=install_dir)
        if do_startmenu:
            sm = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                              "Microsoft", "Windows", "Start Menu", "Programs")
            folder = os.path.join(sm, APP_NAME)
            create_shortcut(os.path.join(folder, APP_NAME + ".lnk"), exe, workdir=install_dir)
            create_shortcut(os.path.join(folder, "卸载 " + APP_NAME + ".lnk"),
                            os.path.join(install_dir, "Uninstall.exe"), workdir=install_dir)
    except Exception as e:
        log("创建快捷方式时出现问题（不影响使用）：%s" % e)

    if progress:
        progress(98, "正在登记卸载信息…")
    register_uninstall(install_dir)
    try:
        with open(os.path.join(install_dir, "install_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"name": APP_NAME, "version": APP_VER, "install_dir": install_dir,
                       "installed_at": time.strftime("%Y-%m-%d %H:%M:%S")}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    if progress:
        progress(100, "安装完成")
    log("安装完成：%s" % install_dir)
    return True, install_dir


# ---------------------------------------------------------------- 卸载
def uninstall(quiet=False, log=print):
    import winreg
    manifest = {}
    mf = os.path.join(os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)),
                      "install_manifest.json")
    if os.path.isfile(mf):
        try:
            with open(mf, encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception:
            manifest = {}
    install_dir = manifest.get("install_dir") or os.path.dirname(os.path.abspath(__file__))

    if IS_WIN and not quiet:
        import ctypes
        r = ctypes.windll.user32.MessageBoxW(
            None, "确定要卸载“%s”吗？\n\n安装位置：%s\n用户设置：%s" % (APP_NAME, install_dir, appdata_dir()),
            "卸载 " + APP_NAME, 0x00000004 | 0x00000020 | 0x00000100)   # 是/否 + 问号 + 默认“否”
        if r != 6:
            return False

    log("正在删除快捷方式…")
    names = [APP_NAME + ".lnk"]
    for p in (os.path.join(os.path.expanduser("~"), "Desktop"),
              os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")):
        for n in names:
            _silent_remove(os.path.join(p, n))
    sm = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                      "Microsoft", "Windows", "Start Menu", "Programs", APP_NAME)
    _silent_rmtree(sm)

    log("正在清理卸载登记…")
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except Exception:
        pass

    log("正在删除用户设置…")
    _silent_rmtree(appdata_dir())

    log("正在删除程序文件…")
    # 自身在安装目录里，先把自己复制到临时目录再删目录
    self_path = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
    tmp = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), "icomremote_uninst.exe")
    if not quiet and getattr(sys, "frozen", False) and os.path.dirname(self_path) == install_dir:
        try:
            shutil.copy2(self_path, tmp)
            subprocess.Popen([tmp, "/S", "--target", install_dir], close_fds=True)
            return True
        except Exception:
            pass
    _silent_rmtree(install_dir)
    if quiet:
        after_self_delete(tmp)
    return True


def after_self_delete(tmp_path):
    try:
        subprocess.Popen('cmd /c ping -n 3 127.0.0.1 >nul & del /q "%s"' % tmp_path,
                         shell=True, creationflags=0x08000000)
    except Exception:
        pass


def _silent_remove(path):
    try:
        if os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


def _silent_rmtree(path):
    def onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o700)
            func(p)
        except Exception:
            pass
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, onerror=onerror)
    except Exception:
        pass


# ---------------------------------------------------------------- 图形界面
def run_gui():
    import tkinter as tk
    from tkinter import filedialog, ttk

    BG = "#161b26"
    CARD = "#1e2534"
    FG = "#e6ebf5"
    MUTED = "#93a0b8"
    ACCENT = "#35d0ba"
    FONT = ("Microsoft YaHei UI", 10)

    root = tk.Tk()
    root.title("%s %s 安装程序" % (APP_NAME, APP_VER))
    root.configure(bg=BG)
    root.resizable(False, False)
    try:
        root.iconbitmap(default="")
    except Exception:
        pass

    W, H = 640, 460
    root.geometry("%dx%d+%d+%d" % (W, H, (root.winfo_screenwidth() - W) // 2,
                                   (root.winfo_screenheight() - H) // 2))

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TProgressbar", troughcolor=CARD, background=ACCENT, bordercolor=CARD)

    autotest = "--autotest" in sys.argv[1:]      # 自检/截图用：自动翻页，不自动启动
    state = {
        "dir": default_install_dir(),
        "desktop": True,
        "startmenu": True,
        "launch": not autotest,
    }
    if autotest:
        state["dir"] = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), "icomremote_autotest")
    frames = {}

    def make_frame():
        f = tk.Frame(root, bg=BG)
        f.place(x=0, y=0, width=W, height=H)
        f.lower()
        return f

    # ---------- 标题条 ----------
    head = tk.Frame(root, bg=CARD, height=86)
    head.place(x=0, y=0, width=W, height=86)
    tk.Label(head, text=APP_NAME, bg=CARD, fg=FG, font=("Microsoft YaHei UI", 16, "bold")).place(x=28, y=18)
    tk.Label(head, text="版本 %s  ·  面向 Icom 业余电台的网络远程控制（中文界面，无需注册）" % APP_VER,
             bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).place(x=30, y=52)

    body = tk.Frame(root, bg=BG)
    body.place(x=0, y=86, width=W, height=H - 86 - 70)

    foot = tk.Frame(root, bg=BG, height=70)
    foot.place(x=0, y=H - 70, width=W, height=70)

    def clear_body():
        for w in body.winfo_children():
            w.destroy()
        for w in foot.winfo_children():
            w.destroy()

    # ---------- 第 1 页：欢迎 ----------
    def page_welcome():
        clear_body()
        tk.Label(body, text="欢迎安装", bg=BG, fg=FG, font=("Microsoft YaHei UI", 13, "bold")).place(x=30, y=18)
        text = (
            "本程序是基于对 Icom RS-BA1 Ver2 的协议逆向重新实现的中文版远程控制软件。\n\n"
            "· 不需要序列号、激活码或联网验证（原版的注册机制未实现）\n"
            "· 支持网络连接电台 / 建立远程电台服务器 / 串口直连 / 演示模式\n"
            "· 支持 Windows 7 SP1、Windows 8.1、Windows 10、Windows 11（64 位）\n\n"
            "安装过程中可以选择安装位置，安装完成后可在“程序和功能”中正常卸载。"
        )
        tk.Label(body, text=text, bg=BG, fg=MUTED, font=FONT, justify="left", anchor="nw").place(
            x=32, y=60, width=W - 64, height=200)

        def nxt():
            page_dir()

        tk.Button(foot, text="下一步 >", command=nxt, bg=ACCENT, fg="#08221e", relief="flat",
                  font=("Microsoft YaHei UI", 10, "bold"), width=12, height=1).place(x=W - 150, y=16)
        tk.Button(foot, text="取消", command=root.destroy, bg=CARD, fg=FG, relief="flat",
                  font=FONT, width=8).place(x=W - 250, y=16)

        if autotest:
            root.after(1200, page_dir)

    # ---------- 第 2 页：目录与选项 ----------
    def page_dir():
        clear_body()
        tk.Label(body, text="选择安装位置", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 13, "bold")).place(x=30, y=18)

        entry = tk.Entry(body, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
                         font=FONT, highlightthickness=1, highlightbackground="#2c364a",
                         highlightcolor=ACCENT)
        entry.place(x=32, y=62, width=W - 190, height=32)
        entry.insert(0, state["dir"])

        def browse():
            d = filedialog.askdirectory(title="选择安装文件夹", initialdir=state["dir"] or "C:\\")
            if d:
                entry.delete(0, "end")
                entry.insert(0, os.path.normpath(d))

        def use_default():
            entry.delete(0, "end")
            entry.insert(0, default_install_dir())

        tk.Button(body, text="浏览…", command=browse, bg=CARD, fg=FG, relief="flat",
                  font=FONT, width=8).place(x=W - 150, y=62, height=32)
        tk.Button(body, text="默认路径", command=use_default, bg=BG, fg=MUTED, relief="flat",
                  font=("Microsoft YaHei UI", 9)).place(x=W - 150, y=100)

        tk.Label(body, text="提示：普通用户权限下建议使用默认路径；装到 Program Files 需要管理员权限。",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9), anchor="w").place(x=32, y=105, width=W - 200)

        v_desk = tk.BooleanVar(value=True)
        v_menu = tk.BooleanVar(value=True)
        v_run = tk.BooleanVar(value=True)
        for i, (txt, var) in enumerate((("创建桌面快捷方式", v_desk),
                                        ("创建开始菜单快捷方式", v_menu),
                                        ("安装完成后立即启动", v_run))):
            cb = tk.Checkbutton(body, text=txt, variable=var, bg=BG, fg=FG, selectcolor=CARD,
                                activebackground=BG, activeforeground=ACCENT,
                                font=FONT, anchor="w", highlightthickness=0, bd=0)
            cb.place(x=32, y=150 + i * 34)

        tk.Label(body, text="安装后约占用 110 MB", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9), anchor="w").place(x=32, y=260)

        def back():
            page_welcome()

        def start():
            d = entry.get().strip().strip('"')
            if not d:
                tk.messagebox.showwarning("安装位置", "请填写安装文件夹。")
                return
            state["dir"] = os.path.normpath(d)
            state["desktop"] = v_desk.get()
            state["startmenu"] = v_menu.get()
            state["launch"] = v_run.get()
            page_progress()

        tk.Button(foot, text="< 上一步", command=back, bg=CARD, fg=FG, relief="flat",
                  font=FONT, width=10).place(x=30, y=16)
        tk.Button(foot, text="安装", command=start, bg=ACCENT, fg="#08221e", relief="flat",
                  font=("Microsoft YaHei UI", 10, "bold"), width=12).place(x=W - 150, y=16)
        tk.Button(foot, text="取消", command=root.destroy, bg=CARD, fg=FG, relief="flat",
                  font=FONT, width=8).place(x=W - 250, y=16)

        if autotest:
            root.after(2600, start)

    # ---------- 第 3 页：进度 ----------
    def page_progress():
        clear_body()
        tk.Label(body, text="正在安装", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 13, "bold")).place(x=30, y=18)
        bar = ttk.Progressbar(body, length=W - 64, mode="determinate", maximum=100)
        bar.place(x=32, y=90)
        status = tk.Label(body, text="准备中…", bg=BG, fg=MUTED, font=FONT, anchor="w")
        status.place(x=32, y=125, width=W - 64)
        logbox = tk.Text(body, height=8, bg="#141a24", fg=MUTED, relief="flat", font=("Consolas", 9),
                         insertbackground=FG, bd=0, highlightthickness=1,
                         highlightbackground="#2c364a", state="disabled")
        logbox.place(x=32, y=170, width=W - 64, height=170)
        logbox.tag_configure("ok", foreground=ACCENT)

        q = queue.Queue()

        def put_log(msg):
            q.put(("log", msg))

        def put_prog(v, msg):
            q.put(("prog", (v, msg)))

        def worker():
            ok, msg = install(state["dir"], state["desktop"], state["startmenu"],
                              progress=put_prog, log=put_log)
            q.put(("done", (ok, msg)))

        threading.Thread(target=worker, daemon=True).start()

        def pump():
            try:
                while True:
                    kind, val = q.get_nowait()
                    if kind == "log":
                        logbox.configure(state="normal")
                        logbox.insert("end", val + "\n")
                        logbox.see("end")
                        logbox.configure(state="disabled")
                    elif kind == "prog":
                        v, m = val
                        bar["value"] = v
                        status.config(text=m)
                    elif kind == "done":
                        ok, msg = val
                        bar["value"] = 100
                        page_done(ok, msg)
                        return
            except queue.Empty:
                pass
            root.after(80, pump)

        root.after(100, pump)

    # ---------- 第 4 页：完成 ----------
    def page_done(ok, msg):
        clear_body()
        if ok:
            tk.Label(body, text="安装完成", bg=BG, fg=ACCENT,
                     font=("Microsoft YaHei UI", 15, "bold")).place(x=30, y=24)
            tk.Label(body, text="已安装到：\n%s" % msg, bg=BG, fg=MUTED, font=FONT,
                     justify="left", anchor="nw").place(x=32, y=70, width=W - 64)
            tk.Label(body, text="可以从桌面快捷方式或开始菜单启动。",
                     bg=BG, fg=MUTED, font=FONT).place(x=32, y=120)

            def open_dir():
                try:
                    os.startfile(state["dir"])
                except Exception:
                    pass

            def launch():
                try:
                    subprocess.Popen([os.path.join(state["dir"], APP_EXE)],
                                     cwd=state["dir"], close_fds=True)
                except Exception:
                    pass
                root.destroy()

            tk.Button(foot, text="打开安装目录", command=open_dir, bg=CARD, fg=FG, relief="flat",
                      font=FONT, width=14).place(x=30, y=16)
            tk.Button(foot, text="完成", command=launch, bg=ACCENT, fg="#08221e", relief="flat",
                      font=("Microsoft YaHei UI", 10, "bold"), width=12).place(x=W - 150, y=16)
            if state["launch"]:
                root.after(400, launch)
        else:
            tk.Label(body, text="安装失败", bg=BG, fg="#ff6b6b",
                     font=("Microsoft YaHei UI", 15, "bold")).place(x=30, y=24)
            tk.Label(body, text=msg, bg=BG, fg=FG, font=FONT, justify="left",
                     anchor="nw", wraplength=W - 70).place(x=32, y=70, width=W - 64)
            tk.Button(foot, text="关闭", command=root.destroy, bg=CARD, fg=FG, relief="flat",
                      font=FONT, width=10).place(x=W - 150, y=16)

    page_welcome()
    root.mainloop()


# ---------------------------------------------------------------- 入口
def parse_args(argv):
    """解析 /S /DIR= /NODESKTOP /NOSTARTMENU /LAUNCH /UNINSTALL /ELEVATED。"""
    opts = {"silent": False, "dir": None, "desktop": True, "startmenu": True,
            "launch": False, "uninstall": False, "elevated": False, "target": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        al = a.lower()
        if al in ("/s", "--silent", "-s"):
            opts["silent"] = True
        elif al.startswith("/dir=") or al.startswith("--dir="):
            opts["dir"] = a.split("=", 1)[1].strip('"')
        elif al in ("/dir", "--dir") and i + 1 < len(argv):
            i += 1
            opts["dir"] = argv[i]
        elif al in ("/nodesktop", "--no-desktop"):
            opts["desktop"] = False
        elif al in ("/nostartmenu", "--no-startmenu"):
            opts["startmenu"] = False
        elif al in ("/launch", "--launch"):
            opts["launch"] = True
        elif al in ("/uninstall", "--uninstall"):
            opts["uninstall"] = True
        elif al in ("/elevated", "--elevated"):
            opts["elevated"] = True
        elif al in ("--target",) and i + 1 < len(argv):
            i += 1
            opts["target"] = argv[i]
        i += 1
    return opts


def elevate_and_run(opts):
    """无管理员权限但要写入受保护目录时，用 UAC 重新启动自己。"""
    import ctypes
    self_path = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
    args = ["/S", '--dir="%s"' % opts["dir"], "/ELEVATED"]
    if not opts["desktop"]:
        args.append("/NODESKTOP")
    if not opts["startmenu"]:
        args.append("/NOSTARTMENU")
    if opts["launch"]:
        args.append("/LAUNCH")
    params = " ".join(args)
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", self_path, params, None, 1)
    return r > 32


def run_silent(opts):
    ok, msg = install(opts["dir"] or default_install_dir(),
                      opts["desktop"], opts["startmenu"], log=lambda m: print(m))
    if ok:
        print("安装成功：%s" % msg)
        if opts["launch"]:
            try:
                subprocess.Popen([os.path.join(msg, APP_EXE)], cwd=msg, close_fds=True)
            except Exception:
                pass
        return 0
    print("安装失败：%s" % msg)
    return 1


def main():
    opts = parse_args(sys.argv[1:])
    enable_dpi_awareness()

    if opts["uninstall"]:
        ok = uninstall(quiet=opts["silent"], log=lambda m: print(m))
        return 0 if ok else 1

    if opts["silent"]:
        return run_silent(opts)

    # GUI 模式下若目录不可写且非管理员，提示提升
    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
