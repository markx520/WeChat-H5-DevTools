import os
import sys
import struct
import ctypes
import platform
import plistlib
from pathlib import Path
from typing import Optional, Dict, Any, List

if sys.platform == "win32":
    import winreg
    from ctypes import wintypes
else:
    winreg = None
    wintypes = None

class WeChatFinder:
    """智能微信安装路径与运行时状态自适应定位器 (支持 3.x / 4.x / 多盘符)"""

    @staticmethod
    def get_pe_version(filepath: Path) -> Optional[str]:
        """通过 Windows 原生 version.dll 读取可执行文件实际 ProductVersion / FileVersion"""
        if sys.platform != "win32" or not filepath or not Path(filepath).exists():
            return None
        try:
            version_dll = ctypes.windll.version
            path_str = str(filepath)
            size = version_dll.GetFileVersionInfoSizeW(path_str, None)
            if not size:
                return None
            res = ctypes.create_string_buffer(size)
            if not version_dll.GetFileVersionInfoW(path_str, 0, size, res):
                return None
            ptr = ctypes.c_void_p()
            length = wintypes.UINT()
            if version_dll.VerQueryValueW(res, "\\", ctypes.byref(ptr), ctypes.byref(length)):
                class VS_FIXEDFILEINFO(ctypes.Structure):
                    _fields_ = [
                        ("dwSignature", wintypes.DWORD),
                        ("dwStrucVersion", wintypes.DWORD),
                        ("dwFileVersionMS", wintypes.DWORD),
                        ("dwFileVersionLS", wintypes.DWORD),
                        ("dwProductVersionMS", wintypes.DWORD),
                        ("dwProductVersionLS", wintypes.DWORD),
                        ("dwFileFlagsMask", wintypes.DWORD),
                        ("dwFileFlags", wintypes.DWORD),
                        ("dwFileOS", wintypes.DWORD),
                        ("dwFileType", wintypes.DWORD),
                        ("dwFileSubtype", wintypes.DWORD),
                        ("dwFileDateMS", wintypes.DWORD),
                        ("dwFileDateLS", wintypes.DWORD),
                    ]
                info = VS_FIXEDFILEINFO.from_address(ptr.value)
                prod_ver = f"{info.dwProductVersionMS >> 16}.{info.dwProductVersionMS & 0xFFFF}.{info.dwProductVersionLS >> 16}.{info.dwProductVersionLS & 0xFFFF}"
                return prod_ver
        except Exception:
            pass
        return None

    @staticmethod
    def get_settings_paths() -> List[Path]:
        """按优先级返回可读取的 settings.json 候选路径"""
        pkg_root = Path(__file__).resolve().parent.parent.parent
        candidates = [
            Path.cwd() / "settings.json",
            pkg_root / "settings.json",
            Path.home() / ".wechat_h5_devtools" / "settings.json",
        ]
        unique = []
        for p in candidates:
            if p not in unique:
                unique.append(p)
        return unique

    @classmethod
    def get_writable_settings_path(cls) -> Path:
        """获取可写入的 settings.json 路径（优先项目/当前目录，只读时降级到用户目录）"""
        pkg_root = Path(__file__).resolve().parent.parent.parent
        if (pkg_root / "pyproject.toml").exists() and os.access(pkg_root, os.W_OK):
            return pkg_root / "settings.json"
        if os.access(Path.cwd(), os.W_OK):
            return Path.cwd() / "settings.json"
        home_cfg = Path.home() / ".wechat_h5_devtools"
        home_cfg.mkdir(parents=True, exist_ok=True)
        return home_cfg / "settings.json"

    @staticmethod
    def get_macos_app_version(filepath: Path) -> Optional[str]:
        """从 macOS .app 包内的 Info.plist 读取微信真实版本号"""
        if sys.platform != "darwin" or not filepath:
            return None
        try:
            p = Path(filepath)
            app_dir = None
            for parent in [p] + list(p.parents):
                if parent.name.endswith(".app"):
                    app_dir = parent
                    break
            if app_dir:
                plist_path = app_dir / "Contents" / "Info.plist"
                if plist_path.is_file():
                    with open(plist_path, "rb") as f:
                        info = plistlib.load(f)
                    ver = info.get("CFBundleShortVersionString") or info.get("CFBundleVersion")
                    if ver:
                        return str(ver).strip()
        except Exception:
            pass
        return None

    @staticmethod
    def _resolve_wechat_candidate(path_obj: Path) -> Optional[Path]:
        """将文件或目录(.app/安装目录)智能解析为可执行文件路径"""
        if not path_obj.exists():
            return None
        if path_obj.is_file():
            return path_obj
        if path_obj.is_dir():
            if sys.platform == "darwin":
                mac_cands = [
                    path_obj / "Contents" / "MacOS" / "WeChat",
                    path_obj / "Contents" / "MacOS" / "Weixin",
                    path_obj / "WeChat.app" / "Contents" / "MacOS" / "WeChat",
                    path_obj / "Weixin.app" / "Contents" / "MacOS" / "Weixin",
                ]
                for c in mac_cands:
                    if c.is_file():
                        return c
            else:
                for exe in ["Weixin.exe", "WeChat.exe"]:
                    if (path_obj / exe).is_file():
                        return path_obj / exe
                    if (path_obj / "Weixin" / exe).is_file():
                        return path_obj / "Weixin" / exe
        return None

    @staticmethod
    def get_pe_arch(filepath: Optional[Path] = None) -> str:
        """解析可执行文件或当前宿主机真实机器架构 (x64 / x86 / ARM64)"""
        if sys.platform != "win32":
            mach = platform.machine().lower()
            if mach in ("arm64", "aarch64"):
                return "ARM64"
            if mach in ("x86_64", "amd64"):
                return "x64"
            return mach or "x64"
        if not filepath or not Path(filepath).exists():
            return "x64"
        try:
            with open(filepath, "rb") as f:
                f.seek(0x3C)
                pe_offset = struct.unpack("<I", f.read(4))[0]
                f.seek(pe_offset + 4)
                machine = struct.unpack("<H", f.read(2))[0]
                if machine == 0x8664:
                    return "x64"
                elif machine == 0x014C:
                    return "x86"
                elif machine == 0xAA64:
                    return "ARM64"
        except Exception:
            pass
        return "x64"

    @classmethod
    def get_wechat_path(cls) -> Optional[Path]:
        """扫描定位本地已安装的微信主程序路径 (支持 Windows 与 macOS)"""
        # 0. 优先检查本地持久化设置 (settings.json)
        try:
            import json
            for settings_file in cls.get_settings_paths():
                if settings_file.is_file():
                    with open(settings_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        cfg_path = data.get("wechat_path")
                        if cfg_path:
                            resolved = cls._resolve_wechat_candidate(Path(cfg_path.strip('"\'')))
                            if resolved:
                                return resolved
        except Exception:
            pass

        # 1. 检查系统环境变量 WECHAT_PATH
        env_path = os.environ.get("WECHAT_PATH")
        if env_path:
            resolved = cls._resolve_wechat_candidate(Path(env_path.strip('"\'')))
            if resolved:
                return resolved

        # 2. 运行态直接感知：从当前运行的微信进程提取绝对物理路径 (先仅取轻量进程名，命中后再取exe，避免全系统句柄扫描卡顿)
        try:
            import psutil
            target_names = {'wechat', 'weixin'} if sys.platform == "darwin" else {'wechat.exe', 'weixin.exe'}
            for p in psutil.process_iter(['name']):
                pname = (p.info.get('name') or '').lower()
                if pname in target_names:
                    try:
                        pexe = p.exe()
                        if pexe:
                            cand = Path(pexe)
                            if cand.exists() and cand.is_file():
                                return cand
                    except Exception:
                        pass
        except Exception:
            pass

        # 3. 检索操作系统标准安装位置
        if sys.platform == "darwin":
            mac_defaults = [
                Path("/Applications/WeChat.app/Contents/MacOS/WeChat"),
                Path("/Applications/Weixin.app/Contents/MacOS/Weixin"),
                Path.home() / "Applications" / "WeChat.app" / "Contents" / "MacOS" / "WeChat",
                Path.home() / "Applications" / "Weixin.app" / "Contents" / "MacOS" / "Weixin",
            ]
            for cand in mac_defaults:
                if cand.exists() and cand.is_file():
                    return cand
            return None

        if sys.platform == "win32":
            registry_keys = [
                (winreg.HKEY_CURRENT_USER, r"Software\Tencent\Weixin", "InstallPath"),
                (winreg.HKEY_CURRENT_USER, r"Software\Tencent\WeChat", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Tencent\WeChat", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Tencent\WeChat", "InstallPath"),
            ]

            for hkey, subkey, val_name in registry_keys:
                try:
                    with winreg.OpenKey(hkey, subkey) as key:
                        install_dir, _ = winreg.QueryValueEx(key, val_name)
                        if install_dir:
                            resolved = cls._resolve_wechat_candidate(Path(install_dir))
                            if resolved:
                                return resolved
                except Exception:
                    pass

        # 4. 检索 Windows 默认标准安装目录
        standard_defaults = [
            Path(r"C:\Program Files\Tencent\Weixin\Weixin.exe"),
            Path(r"C:\Program Files\Tencent\WeChat\WeChat.exe"),
            Path(r"C:\Program Files (x86)\Tencent\WeChat\WeChat.exe"),
            Path(r"D:\Software\WeChat\Weixin\Weixin.exe"),
            Path(r"D:\Software\WeChat\WeChat.exe"),
            Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tencent\Weixin\Weixin.exe")),
            Path(os.path.expandvars(r"%APPDATA%\Tencent\WeChat\WeChat.exe")),
        ]

        for cand in standard_defaults:
            if cand.exists() and cand.is_file():
                return cand

        return None

    @classmethod
    def get_runtime_status(cls) -> Dict[str, Any]:
        """动态感知当前宿主机微信运行拓扑、真实版本号与沙箱矩阵"""
        wechat_procs = []
        renderer_procs = []
        is_mac = (sys.platform == "darwin")

        try:
            import psutil
            for p in psutil.process_iter(['pid', 'name']):
                try:
                    pname = (p.info.get('name') or '').lower()
                    is_target = False
                    is_main_cand = False
                    if is_mac:
                        if pname in ('wechat', 'weixin'):
                            is_target = True
                            is_main_cand = True
                        elif 'wechatappex' in pname or 'wechat helper' in pname or 'weixinext' in pname:
                            is_target = True
                    else:
                        if pname in ('wechat.exe', 'weixin.exe'):
                            is_target = True
                            is_main_cand = True
                        elif pname in ('wechatappex.exe', 'weixinext.exe'):
                            is_target = True

                    if not is_target:
                        continue

                    try:
                        pexe = p.exe() or ''
                    except Exception:
                        pexe = ''
                    try:
                        ctime = p.create_time()
                    except Exception:
                        ctime = 0
                    try:
                        ppid = p.ppid()
                    except Exception:
                        ppid = None

                    p._cached_detail = {
                        'pid': p.info['pid'],
                        'name': p.info.get('name') or '',
                        'ppid': ppid,
                        'create_time': ctime,
                        'exe': pexe,
                    }
                    if is_main_cand:
                        wechat_procs.append(p)
                    else:
                        renderer_procs.append(p)
                except Exception:
                    pass
        except Exception:
            pass

        # 1. 微信进程正在运行
        if wechat_procs:
            wechat_procs.sort(key=lambda x: x._cached_detail['create_time'])
            main_p = wechat_procs[0]
            main_detail = main_p._cached_detail
            main_pid = main_detail['pid']
            main_name = main_detail['name'] or ('WeChat' if is_mac else 'Weixin.exe')
            main_exe = main_detail['exe'] or ''
            if is_mac:
                real_ver = (cls.get_macos_app_version(Path(main_exe)) if main_exe else None) or 'macOS 4.x'
            else:
                real_ver = cls.get_pe_version(Path(main_exe)) if main_exe else '4.x'
            arch = cls.get_pe_arch(Path(main_exe) if main_exe else None)

            # 探测 RadiumWMPF 内核版本
            radium_ver = "macOS WKWebView / Chromium" if is_mac else "RadiumWMPF (Chromium 122)"
            if renderer_procs:
                for r in renderer_procs:
                    exe_str = r._cached_detail['exe'] or ''
                    if 'RadiumWMPF' in exe_str:
                        parts = exe_str.split(os.sep)
                        if 'RadiumWMPF' in parts:
                            idx = parts.index('RadiumWMPF')
                            if idx + 1 < len(parts) and parts[idx + 1].isdigit():
                                radium_ver = f"RadiumWMPF (Build {parts[idx + 1]})"
                                break

            # 组装渲染沙箱与进程矩阵
            matrix = [
                {
                    "name": main_name,
                    "pid": main_pid,
                    "arch": arch,
                    "kernel": f"微信 {real_ver} 主程序",
                    "entry": "主信道",
                    "status": "已连接",
                    "is_main": True
                }
            ]

            if renderer_procs:
                master_renderer = renderer_procs[0]._cached_detail
                matrix.append({
                    "name": master_renderer['name'] or "WeChatAppEx",
                    "pid": master_renderer['pid'],
                    "arch": arch,
                    "kernel": "网页渲染引擎",
                    "entry": "调试端口: 8899",
                    "status": "就绪",
                    "is_main": False
                })
                sub_count = len(renderer_procs) - 1
                if sub_count > 0:
                    second_renderer = renderer_procs[1]._cached_detail
                    matrix.append({
                        "name": f"{master_renderer['name'] or 'WeChatAppEx'} ({sub_count} 个页面)",
                        "pid": second_renderer['pid'],
                        "arch": arch,
                        "kernel": "页面渲染池",
                        "entry": "内部通道",
                        "status": "正常",
                        "is_main": False
                    })

            return {
                "is_running": True,
                "wechat_pid": main_pid,
                "wechat_version": real_ver,
                "process_name": main_name,
                "exe_path": main_exe,
                "arch": arch,
                "kernel": radium_ver,
                "wechat_count": len(wechat_procs),
                "renderer_count": len(renderer_procs),
                "process_matrix": matrix,
                "status_text": f"微信 {real_ver} 已连接 (PID: {main_pid})"
            }

        # 2. 微信未在运行，探测磁盘安装信息
        installed_path = cls.get_wechat_path()
        if installed_path:
            if is_mac:
                real_ver = cls.get_macos_app_version(installed_path) or 'macOS 4.x'
                default_kernel = "macOS WKWebView (待就绪)"
            else:
                real_ver = cls.get_pe_version(installed_path) or '4.x'
                default_kernel = "RadiumWMPF (待就绪)"
            arch = cls.get_pe_arch(installed_path)
            return {
                "is_running": False,
                "wechat_pid": None,
                "wechat_version": real_ver,
                "process_name": installed_path.name,
                "exe_path": str(installed_path),
                "arch": arch,
                "kernel": default_kernel,
                "wechat_count": 0,
                "renderer_count": 0,
                "process_matrix": [
                    {
                        "name": installed_path.name,
                        "pid": "-",
                        "arch": arch,
                        "kernel": f"WeChat {real_ver} (未运行)",
                        "entry": "-",
                        "status": "待启动",
                        "is_main": True
                    }
                ],
                "status_text": f"微信未运行 (已探测到本地版本: {real_ver})"
            }

        return {
            "is_running": False,
            "wechat_pid": None,
            "wechat_version": "未检测到",
            "process_name": "-",
            "exe_path": "",
            "arch": cls.get_pe_arch(None),
            "kernel": "未知",
            "wechat_count": 0,
            "renderer_count": 0,
            "process_matrix": [],
            "status_text": "未检测到微信安装或运行"
        }
