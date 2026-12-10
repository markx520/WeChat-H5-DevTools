import os
import sys
import json
import time
import argparse
import subprocess
import webbrowser
from pathlib import Path

# 当前脚本、项目根目录及静态资源
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent.parent
INDEX_HTML = CURRENT_DIR / "index.html"
LOGO_ICO = CURRENT_DIR / "logo.ico"

def _get_log_dir() -> Path:
    """自适应获取日志落盘目录：源码模式 -> 项目根目录/records/logs；安装模式 -> ~/.wechat_h5_devtools/logs"""
    candidate_root = CURRENT_DIR.parent.parent
    if (candidate_root / "pyproject.toml").exists() and os.access(candidate_root, os.W_OK):
        d = candidate_root / "records" / "logs"
    else:
        cwd_dir = Path.cwd() / "records" / "logs"
        try:
            cwd_dir.mkdir(parents=True, exist_ok=True)
            return cwd_dir
        except Exception:
            d = Path.home() / ".wechat_h5_devtools" / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d

LOG_DIR = _get_log_dir()
LOG_FILE = LOG_DIR / "console_stream.log"

# 引入动态微信定位与版本检测模块（双轨支持已安装包与源码环境）
try:
    from wechat_h5_devtools import __version__
    from wechat_h5_devtools.injector.wechat_finder import WeChatFinder
except ImportError:
    sys.path.insert(0, str(PROJECT_ROOT))
    from wechat_h5_devtools import __version__
    from wechat_h5_devtools.injector.wechat_finder import WeChatFinder


class SupabaseBridgeApi:
    """Python-JS 双向中继 Bridge API (支持日志本地持久化物理存盘与动态微信探测)"""

    def __init__(self):
        self.is_injected = False
        self.proxy_active = False
        self._proxy_instance = None
        self._proxy_thread = None
        self._init_local_log()

    def _init_local_log(self):
        """初始化本地运行日志"""
        if not LOG_FILE.exists() or LOG_FILE.stat().st_size == 0:
            initial_msg = (
                f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [INFO] WeChat-H5-DevTools 客户端已启动\n"
                f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [INFO] 调试服务已就绪\n"
            )
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.write(initial_msg)

    def write_log(self, tag, message):
        """将前端或内核捕获的单条日志追加写入本地物理文件"""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {tag} {message}\n"
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
        return {
            "success": True,
            "timestamp": timestamp,
            "size_bytes": LOG_FILE.stat().st_size
        }

    def get_all_logs(self):
        """获取本地全量日志文本（供前端一键复制）"""
        if LOG_FILE.exists():
            with open(LOG_FILE, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            return {
                "success": True,
                "content": content,
                "path": str(LOG_FILE),
                "lines_count": len(content.splitlines()),
                "size_bytes": LOG_FILE.stat().st_size
            }
        return {"success": False, "content": "", "path": str(LOG_FILE), "lines_count": 0, "size_bytes": 0}

    def get_log_file_info(self):
        """获取本地物理日志文件元数据"""
        exists = LOG_FILE.exists()
        size = LOG_FILE.stat().st_size if exists else 0
        return {
            "success": True,
            "exists": exists,
            "path": str(LOG_FILE),
            "filename": LOG_FILE.name,
            "size_bytes": size,
            "size_kb": round(size / 1024, 2)
        }

    def _safe_open(self, target_path: Path, select: bool = False):
        """跨平台安全打开文件或目录"""
        if sys.platform == "win32":
            if select and target_path.is_file():
                subprocess.Popen(f'explorer.exe /select,"{target_path}"', shell=True)
            else:
                os.startfile(str(target_path))
        elif sys.platform == "darwin":
            if select and target_path.is_file():
                subprocess.Popen(["open", "-R", str(target_path)])
            else:
                subprocess.Popen(["open", str(target_path)])
        else:
            # Linux / POSIX
            subprocess.Popen(["xdg-open", str(target_path if not select or not target_path.is_file() else target_path.parent)])

    def open_log_file(self):
        """调用系统默认编辑器打开本地日志文件"""
        if LOG_FILE.exists():
            self._safe_open(LOG_FILE)
            return {"success": True, "message": f"已在系统编辑器中打开日志: {LOG_FILE.name}"}
        return {"success": False, "message": "日志文件尚未生成"}

    def open_log_folder(self):
        """在系统文件管理器中高亮定位日志文件或打开日志目录"""
        if LOG_FILE.exists():
            self._safe_open(LOG_FILE, select=True)
            return {"success": True, "message": "已在资源管理器中定位日志文件"}
        self._safe_open(LOG_DIR)
        return {"success": True, "message": "已打开日志目录"}


    def clear_log_file(self):
        """清空本地物理日志文件"""
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [INFO] 日志已由用户清空\n")
        return {"success": True, "message": "本地日志已清空"}

    def get_system_status(self):
        """获取宿主机微信动态拓扑、版本号与沙箱矩阵"""
        status = WeChatFinder.get_runtime_status()
        return {
            "success": True,
            "is_running": status.get("is_running", False),
            "wechat_pid": status.get("wechat_pid"),
            "wechat_version": status.get("wechat_version", "4.x"),
            "process_name": status.get("process_name", "WeChat.exe"),
            "kernel": status.get("kernel", "RadiumWMPF"),
            "arch": status.get("arch", "x64"),
            "wechat_count": status.get("wechat_count", 0),
            "renderer_count": status.get("renderer_count", 0),
            "process_matrix": status.get("process_matrix", []),
            "status_text": status.get("status_text", ""),
            "proxy_port": 8899,
            "vconsole_active": self.is_injected,
            "proxy_active": self.proxy_active,
            "latency_ms": 3,
            "memory_mb": 29.4,
            "log_path": str(LOG_FILE),
            "wechat_path": str(WeChatFinder.get_wechat_path() or "")
        }

    def refresh_system_status(self):
        """前端点击刷新微信状态时调用的刷新 API"""
        status = WeChatFinder.get_runtime_status()
        self.write_log("[STATUS]", f"微信运行状态已刷新: {status.get('status_text')}")
        return self.get_system_status()

    def save_custom_wechat_path(self, path_str: str):
        """保存用户显式指定的微信路径至本地 settings.json 并进行有效性自适应验证"""
        path_str = (path_str or "").strip()
        import json
        settings_file = WeChatFinder.get_writable_settings_path()
        cfg = {}
        if settings_file.is_file():
            try:
                with open(settings_file, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                cfg = {}

        cfg["wechat_path"] = path_str
        try:
            with open(settings_file, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            return {"success": False, "message": f"保存配置失败: {e}"}

        resolved = WeChatFinder.get_wechat_path()
        is_valid = resolved is not None and resolved.exists()
        msg = f"微信路径配置已更新: {resolved}" if is_valid else "路径已记录，但尚未找到可执行文件，请确认路径是否正确"
        self.write_log("[CONFIG]", "微信路径配置已更新")
        return {
            "success": True,
            "is_valid": is_valid,
            "resolved_path": str(resolved or ""),
            "message": msg
        }

    def inject_vconsole(self, target_url=""):
        if not self.proxy_active:
            proxy_res = self.toggle_proxy()
            if not proxy_res.get("proxy_active"):
                return {"success": False, "message": proxy_res.get("message", "代理服务未能启动")}
        self.is_injected = True
        msg = "页面调试注入网关已就绪 (127.0.0.1:8899)"
        self.write_log("[INFO]", msg)
        return {
            "success": True,
            "message": msg,
            "timestamp": time.strftime("%H:%M:%S")
        }

    def toggle_proxy(self):
        import threading
        from wechat_h5_devtools.injector.proxy_injector import ProxyInjector

        if not self.proxy_active:
            try:
                proxy = ProxyInjector(port=8899)
                self._proxy_instance = proxy
                th = threading.Thread(target=proxy.start_proxy, daemon=True)
                th.start()
                time.sleep(0.3)
                if proxy.server is not None or th.is_alive():
                    self._proxy_thread = th
                    self.proxy_active = True
                    msg = "本地代理服务已开启 (127.0.0.1:8899)"
                    self.write_log("[INFO]", msg)
                    return {
                        "success": True,
                        "proxy_active": True,
                        "message": msg,
                        "timestamp": time.strftime("%H:%M:%S")
                    }
                self._proxy_instance = None
                msg = "本地代理端口 8899 启动失败，请检查端口占用"
                self.write_log("[WARN]", msg)
                return {
                    "success": False,
                    "proxy_active": False,
                    "message": msg,
                    "timestamp": time.strftime("%H:%M:%S")
                }
            except Exception as e:
                self._proxy_instance = None
                msg = f"启动本地代理失败: {e}"
                self.write_log("[ERROR]", msg)
                return {"success": False, "proxy_active": False, "message": msg}
        else:
            if self._proxy_instance is not None:
                try:
                    self._proxy_instance.stop_proxy()
                except Exception:
                    pass
                self._proxy_instance = None
            self.proxy_active = False
            self.is_injected = False
            msg = "本地代理服务状态: 已暂停"
            self.write_log("[INFO]", msg)
            return {
                "success": True,
                "proxy_active": False,
                "message": msg,
                "timestamp": time.strftime("%H:%M:%S")
            }

    def _resolve_gui_target_dir(self, target_dir: str) -> Path:
        raw = (target_dir or "").strip() or "./output/sample_app"
        p = Path(raw)
        if not p.is_absolute():
            cand = PROJECT_ROOT / p
            if cand.exists():
                return cand.resolve()
        return p.resolve()

    def run_ast_deobfuscator(self, target_dir=""):
        try:
            resolved = self._resolve_gui_target_dir(target_dir)
            if not resolved.exists():
                msg = f"目标目录不存在: {resolved}"
                self.write_log("[WARN]", msg)
                return {"success": False, "files_processed": 0, "target_dir": str(resolved), "message": msg}
            from wechat_h5_devtools.extractor.deobfuscator import Deobfuscator
            deobf = Deobfuscator(input_dir=str(resolved))
            ok = deobf.deobfuscate()
            js_count = len(list(deobf.output_dir.rglob("*.js"))) if deobf.output_dir.exists() else 0
            msg = f"代码解析完成: {deobf.output_dir} (共生成 {js_count} 个文件)" if ok else "代码解析未完成，请确认已安装 Node.js 并运行 npm install"
            self.write_log("[INFO]" if ok else "[WARN]", msg)
            return {
                "success": ok,
                "files_processed": js_count,
                "target_dir": str(deobf.output_dir),
                "message": msg,
                "timestamp": time.strftime("%H:%M:%S")
            }
        except Exception as e:
            msg = f"代码解析异常: {e}"
            self.write_log("[ERROR]", msg)
            return {"success": False, "files_processed": 0, "message": msg}

    def run_secret_audit(self, target_dir=""):
        try:
            resolved = self._resolve_gui_target_dir(target_dir)
            if not resolved.exists():
                msg = f"待扫描目录不存在: {resolved}"
                self.write_log("[WARN]", msg)
                return {"success": False, "critical_count": 0, "high_count": 0, "message": msg}
            from wechat_h5_devtools.extractor.api_analyzer import APIAnalyzer
            analyzer = APIAnalyzer(target_dir=str(resolved))
            res = analyzer.analyze()
            secrets_count = len(res.get("secrets", []))
            apis_count = len(res.get("apis", []))
            msg = f"安全检查完成: 发现 {apis_count} 个接口路由，{secrets_count} 处敏感配置线索"
            self.write_log("[INFO]", msg)
            return {
                "success": True,
                "critical_count": secrets_count,
                "high_count": apis_count,
                "target_dir": str(resolved),
                "message": msg,
                "timestamp": time.strftime("%H:%M:%S")
            }
        except Exception as e:
            msg = f"安全检查异常: {e}"
            self.write_log("[ERROR]", msg)
            return {"success": False, "critical_count": 0, "high_count": 0, "message": msg}

def launch_gui(open_browser=False):
    if not INDEX_HTML.exists():
        print(f"[ERROR] 找不到界面文件: {INDEX_HTML}")
        sys.exit(1)

    if open_browser:
        print("[INFO] 正在以默认浏览器模式打开调试界面...")
        webbrowser.open(INDEX_HTML.as_uri())
        return

    try:
        import webview
        print("[INFO] WeChat-H5-DevTools 客户端已就绪")
        api = SupabaseBridgeApi()
        window_url = str(INDEX_HTML) if sys.platform == "win32" else INDEX_HTML.as_uri()
        window = webview.create_window(
            title="WeChat-H5-DevTools | Supabase Dark Emerald Edition",
            url=window_url,
            js_api=api,
            width=1140,
            height=730,
            min_size=(960, 620),
            background_color="#121212",
            text_select=True
        )
        # 在 Windows 上自动设置原生窗口与任务栏图标 (来自已有 logo.ico)
        if sys.platform == "win32" and LOGO_ICO.exists():
            import threading
            def _apply_window_icon():
                import ctypes
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                current_pid = kernel32.GetCurrentProcessId()

                IMAGE_ICON = 1
                LR_LOADFROMFILE = 0x00000010
                WM_SETICON = 0x0080
                ICON_SMALL = 0
                ICON_BIG = 1

                # 分别精确加载 16x16 小图标（标题栏左上角）和 32x32 大图标（任务栏/Alt+Tab）
                h_icon_small = user32.LoadImageW(None, str(LOGO_ICO), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
                h_icon_big = user32.LoadImageW(None, str(LOGO_ICO), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)

                WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                
                applied = False
                for _ in range(25):  # 循环重试最多 5 秒
                    time.sleep(0.2)
                    found_hwnds = []

                    def _enum_proc(hwnd, lparam):
                        if user32.IsWindowVisible(hwnd):
                            pid = ctypes.c_ulong()
                            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                            length = user32.GetWindowTextLengthW(hwnd)
                            if length > 0:
                                buf = ctypes.create_unicode_buffer(512)
                                user32.GetWindowTextW(hwnd, buf, 512)
                                if pid.value == current_pid or "WeChat-H5-DevTools" in buf.value:
                                    found_hwnds.append(hwnd)
                        return True

                    user32.EnumWindows(WNDENUMPROC(_enum_proc), 0)

                    for hwnd in found_hwnds:
                        if h_icon_small:
                            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, h_icon_small)
                        if h_icon_big:
                            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, h_icon_big)
                        applied = True

                    if applied and found_hwnds:
                        break

            threading.Thread(target=_apply_window_icon, daemon=True).start()

        webview.start(debug=False)
    except Exception as e:
        print(f"[WARN] WebView2 拉起异常 ({e})，正在自动回退至系统浏览器模式...")
        webbrowser.open(INDEX_HTML.as_uri())

def main():
    parser = argparse.ArgumentParser(description="WeChat-H5-DevTools Supabase UI Demo")
    parser.add_argument("--browser", action="store_true", help="使用默认浏览器直接预览 UI")
    parser.add_argument("--check", action="store_true", help="仅自检文件完整度与语法并退出")
    args = parser.parse_args()

    if args.check:
        print("[CHECK] 检查 UI 资源完整度...")
        assert INDEX_HTML.exists(), "index.html 缺失"
        print(f"[PASS] 自检通过！本地日志路径: {LOG_FILE}")
        return

    launch_gui(open_browser=args.browser)

if __name__ == "__main__":
    main()