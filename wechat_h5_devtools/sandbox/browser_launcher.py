import os
import sys
import subprocess
import shutil
from pathlib import Path
from typing import Optional

from ..utils.logger import log_info, log_warn, log_error, log_step
from .user_agents import get_wechat_ua

class BrowserLauncher:
    """脱机高保真微信沙箱浏览器拉起引擎"""

    def __init__(self, browser_type: str = "edge"):
        self.browser_type = browser_type.lower()

    def find_browser_exe(self) -> Optional[str]:
        if self.browser_type == "chrome":
            if sys.platform == "darwin":
                candidates = [
                    shutil.which("google-chrome"),
                    shutil.which("chrome"),
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                    str(Path.home() / "Applications" / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"),
                    "/Applications/Chromium.app/Contents/MacOS/Chromium",
                ]
            elif sys.platform == "win32":
                candidates = [
                    shutil.which("chrome"),
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
                    r"D:\Software\Chrome\chrome.exe"
                ]
            else:
                candidates = [
                    shutil.which("google-chrome"),
                    shutil.which("google-chrome-stable"),
                    shutil.which("chromium"),
                    shutil.which("chromium-browser"),
                ]
        else:
            if sys.platform == "darwin":
                candidates = [
                    shutil.which("microsoft-edge"),
                    shutil.which("msedge"),
                    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                    str(Path.home() / "Applications" / "Microsoft Edge.app" / "Contents" / "MacOS" / "Microsoft Edge"),
                ]
            elif sys.platform == "win32":
                candidates = [
                    shutil.which("msedge"),
                    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe")
                ]
            else:
                candidates = [
                    shutil.which("microsoft-edge"),
                    shutil.which("microsoft-edge-stable"),
                ]

        for cand in candidates:
            if cand and Path(cand).exists():
                return str(cand)
        return None

    @staticmethod
    def _get_writable_runtime_base() -> Path:
        """获取可写运行时数据目录，防止 pip 安装至系统只读目录时 PermissionError"""
        pkg_root = Path(__file__).resolve().parent.parent.parent
        if (pkg_root / "pyproject.toml").exists() and os.access(pkg_root, os.W_OK):
            return pkg_root / "output"
        if os.access(Path.cwd(), os.W_OK):
            return Path.cwd() / "output"
        return Path.home() / ".wechat_h5_devtools" / "output"

    def _build_mock_extension(self) -> Path:
        """生成自动注入 WeixinJSBridge & JSSDK 的轻量临时扩展"""
        pkg_ext = Path(__file__).parent / "_runtime_extension"
        try:
            pkg_ext.mkdir(parents=True, exist_ok=True)
            test_file = pkg_ext / ".write_check"
            test_file.write_text("ok", encoding="utf-8")
            test_file.unlink(missing_ok=True)
            ext_dir = pkg_ext
        except Exception:
            ext_dir = self._get_writable_runtime_base() / "_runtime_extension"
            ext_dir.mkdir(parents=True, exist_ok=True)

        bridge_js = (Path(__file__).parent / "polyfills" / "weixin_bridge.js").read_text(encoding="utf-8")
        jssdk_js = (Path(__file__).parent / "polyfills" / "jssdk_mock.js").read_text(encoding="utf-8")
        
        injected_content = bridge_js + "\n\n" + jssdk_js
        (ext_dir / "inject.js").write_text(injected_content, encoding="utf-8")

        manifest = {
            "manifest_version": 3,
            "name": "WeChat-H5-DevTools Mock Extension",
            "version": "1.0.0",
            "content_scripts": [
                {
                    "matches": ["<all_urls>"],
                    "js": ["inject.js"],
                    "run_at": "document_start",
                    "world": "MAIN"
                }
            ]
        }
        import json
        (ext_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return ext_dir

    @staticmethod
    def _find_free_cdp_port(start_port: int = 9222) -> int:
        import socket
        for p in range(start_port, start_port + 50):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
        return start_port

    def launch(self, target_url: str, platform_ua: str = "ios", open_devtools: bool = True) -> bool:
        browser_exe = self.find_browser_exe()
        if not browser_exe:
            log_error(f"未在系统中找到 {self.browser_type} 浏览器可执行文件！")
            return False

        ua = get_wechat_ua(platform_ua)
        log_info(f"正在拉起高保真微信沙箱 [{self.browser_type.upper()}]...")
        log_info(f"模拟终端平台: [bold cyan]{platform_ua.upper()} WeChat[/bold cyan]")
        log_info(f"目标访问 URL: {target_url}")

        # 自动生成 WeixinJSBridge & JSSDK 毫秒级自注入扩展
        ext_path = self._build_mock_extension()
        log_step(f"已动态挂载 JSSDK / WeixinJSBridge 自动注入扩展: {ext_path.name}")

        profile_dir = self._get_writable_runtime_base() / "sandbox_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)

        cdp_port = self._find_free_cdp_port(9222)

        args = [
            browser_exe,
            f"--user-agent={ua}",
            f"--user-data-dir={profile_dir}",
            f"--load-extension={ext_path}",
            f"--remote-debugging-port={cdp_port}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
        ]

        if open_devtools:
            args.append("--auto-open-devtools-for-tabs")

        args.append(target_url)

        try:
            log_step(f"拉起独立沙箱浏览器并激活 {cdp_port} 端口 CDP 协议与满血 F12...")
            subprocess.Popen(args)
            log_info("浏览器沙箱已启动！页面已注入 WeixinJSBridge 移动端挡板。")
            log_info(f"CDP 调试协议端点: [bold green]http://127.0.0.1:{cdp_port}[/bold green]")
            log_info(f"目标列表接口: [bold cyan]http://127.0.0.1:{cdp_port}/json[/bold cyan]")
            return True
        except Exception as e:
            log_error(f"启动浏览器失败: {e}")
            return False
