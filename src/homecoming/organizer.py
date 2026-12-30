"""Smart rule-based iOS Home Screen organizer and layout builder."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from homecoming.device import is_app_icon, is_folder, is_widget


# High-frequency everyday apps kept directly on Page 1 (if installed)
PAGE1_PRIORITY_BUNDLES: list[str] = [
    "com.tencent.xin",           # 微信
    "com.alipay.iphoneclient",   # 支付宝
    "com.apple.camera",          # 相机
    "com.apple.mobileslideshow", # 照片
    "com.apple.Preferences",     # 设置
    "com.apple.AppStore",        # App Store
    "com.apple.mobilecal",       # 日历
    "com.apple.mobilenotes",     # 备忘录
    "com.apple.mobiletimer",     # 时钟
    "com.apple.weather",         # 天气
    "com.autonavi.amap",         # 高德地图
    "com.apple.Maps",            # 地图
    "com.ss.iphone.ugc.Aweme",   # 抖音
    "com.xingin.discover",       # 小红书
    "tv.danmaku.bilianime",      # 哔哩哔哩
    "com.taobao.taobao4iphone",  # 淘宝
    "com.meituan.imeituan",      # 美团
    "com.openai.chat",           # ChatGPT
    "com.google.Gemini",         # Gemini
    "com.anthropic.claude",      # Claude
]


@dataclass(frozen=True)
class CategoryRule:
    name: str
    bundle_keywords: tuple[str, ...]
    name_keywords: tuple[str, ...]


CATEGORY_RULES: list[CategoryRule] = [
    CategoryRule(
        name="社交沟通",
        bundle_keywords=(
            "tencent.xin", "tencent.mqq", "tencent.meeting", "discord",
            "telegraph", "telegram", "dingtalk", "laiwang", "feishu", "lark",
            "weibo", "sina.weibo", "xingin.discover", "zhihu", "whatsapp",
            "twitter", "atebits", "reddit", "slack", "zoom", "facetime",
            "mobilemail", "mobilesms", "mobilephone", "soul", "momo",
            "instagram", "facebook", "messenger", "threads", "line", "skype",
            "douban", "tieba", "v2ex", "jike",
        ),
        name_keywords=(
            "微信", "钉钉", "飞书", "微博", "小红书", "知乎", "会议",
            "邮件", "邮箱", "短信", "社交", "聊天", "豆瓣", "贴吧", "论坛",
            "社区", "即刻", "脉脉", "领英", "LinkedIn", "Discord", "Telegram",
        ),
    ),
    CategoryRule(
        name="AI 与效率",
        bundle_keywords=(
            "openai", "anthropic", "claude", "gemini", "deepseek", "kimi",
            "moonshot", "doubao", "perplexity", "poe", "coze", "notion",
            "obsidian", "evernote", "yinxiang", "flomo", "craft", "bear",
            "mobilenotes", "reminders", "mobilecal", "freeform", "pages",
            "numbers", "keynote", "microsoft.office", "wps", "kingsoft",
            "baidu.netdisk", "aliyundrive", "dropbox", "googledrive",
            "onedrive", "translate", "deepl", "youdao", "camscanner",
            "ticktick", "todoist", "things", "goodnotes", "notability",
            "marginnote", "xmind", "mindnode", "anki", "duolingo",
            "ibooks", "kindle", "weread", "tencent.weread",
        ),
        name_keywords=(
            "GPT", "Claude", "Gemini", "DeepSeek", "Kimi", "豆包",
            "元宝", "通义", "文心", "智谱", "笔记", "备忘", "日历", "提醒",
            "文档", "表格", "讲演", "WPS", "Office", "网盘", "云盘", "翻译",
            "词典", "扫描", "待办", "思维导图", "阅读", "读书", "图书",
            "无边记", "学习", "背单词", "刷题", "课程",
        ),
    ),
    CategoryRule(
        name="金融支付",
        bundle_keywords=(
            "alipay", "passbook", "stocks", "icbc", "cmb", "ccb", "abc",
            "boc", "bank", "unionpay", "cloudquickpass", "futu", "tiger",
            "eastmoney", "ths", "xueqiu", "antfortune", "wallet", "metamask",
            "okx", "binance", "coinbase", "imtoken", "tokenpocket", "phantom",
            "trustwallet", "paypal", "wise", "revolut", "stripe", "pingan",
        ),
        name_keywords=(
            "支付宝", "银行", "钱包", "云闪付", "招行", "工行", "建行", "农行",
            "中行", "交行", "平安", "证券", "股市", "股票", "基金", "理财",
            "同花顺", "东方财富", "雪球", "富途", "记账", "保险", "税务",
            "个税", "医保", "社保", "公积金", "交易所", "数字人民币",
        ),
    ),
    CategoryRule(
        name="购物外卖",
        bundle_keywords=(
            "taobao", "fleamarket", "360buy", "jdmobile", "pinduoduo",
            "xunmeng", "meituan", "eleme", "hema", "samsclub", "costco",
            "dewu", "duapp", "smzdm", "mishop", "store.jolly", "amazon",
            "alibaba", "alimama", "starbucks", "luckin", "kfc", "mcdonalds",
            "vipshop", "suning", "kaola", "yuedanba", "zfrontier", "nike",
            "adidas", "uniqlo", "ikea",
        ),
        name_keywords=(
            "淘宝", "天猫", "闲鱼", "京东", "拼多多", "美团", "外卖", "饿了么",
            "闪购", "盒马", "山姆", "得物", "什么值得买", "商城", "购物",
            "团购", "优惠", "省钱", "肯德基", "麦当劳", "星巴克", "瑞幸",
            "霸王茶姬", "喜茶", "奈雪", "买菜", "超市", "百货", "快递", "菜鸟",
            "顺丰", "丰巢", "转转", "唯品会", "阿里巴巴", "多多",
        ),
    ),
    CategoryRule(
        name="影音娱乐",
        bundle_keywords=(
            "bilianime", "bilibili", "aweme", "tiktok", "youtube", "netflix",
            "iqiyi", "qiyi", "tencent.live4iphone", "youku", "mgtv", "douyu",
            "huya", "cloudmusic", "qqmusic", "spotify", "apple.music",
            "apple.tv", "podcasts", "ximalaya", "kugou", "kuwo", "kuaishou",
            "gifmaker", "plex", "infuse", "nplayer", "vlc", "imdb", "maoyan",
            "taopiaopiao", "damai",
        ),
        name_keywords=(
            "哔哩哔哩", "B站", "抖音", "快手", "视频", "音乐", "网易云",
            "播客", "听书", "喜马拉雅", "斗鱼", "虎牙", "直播", "影视",
            "电影", "追剧", "动漫", "漫画", "爱奇艺", "优酷", "芒果", "大麦",
            "猫眼", "淘票票", "K歌", "唱吧", "播放器", "电视",
        ),
    ),
    CategoryRule(
        name="出行生活",
        bundle_keywords=(
            "amap", "autonavi", "baidumap", "apple.maps", "didi", "uber",
            "ctrip", "fliggy", "qunar", "12306", "umetrip", "variflight",
            "airbnb", "booking", "dianping", "autohome", "dongchedi",
            "yiche", "haoche", "tesla", "nio", "xpeng", "lixiang", "byd",
            "xiaomi.mico", "mihome", "mijia", "apple.home", "apple.health",
            "apple.fitness", "keep", "xiachufang", "anjuke", "ke.com",
            "lianjia", "weather", "12123", "etc",
        ),
        name_keywords=(
            "地图", "导航", "打车", "滴滴", "出行", "地铁", "公交", "铁路",
            "12306", "携程", "飞猪", "去哪儿", "航旅", "机票", "酒店",
            "汽车", "二手车", "加油", "充电", "交管", "违章", "停车",
            "点评", "美食", "下厨房", "菜谱", "租房", "安居客", "贝壳",
            "链家", "米家", "音箱", "智能", "家庭", "健康", "健身", "运动",
            "天气", "医院", "挂号", "体检", "宠物", "生活", "乐活",
        ),
    ),
    CategoryRule(
        name="摄影修图",
        bundle_keywords=(
            "camera", "mobileslideshow", "lightroom", "photoshop", "vsco",
            "snapseed", "meitu", "xingtu", "jianying", "capcut", "imovie",
            "clips", "halide", "nomo", "dazz", "b612", "faceu", "wuta",
            "ulike", "huangyou", "canva", "procreate", "garageband",
        ),
        name_keywords=(
            "相机", "照片", "相册", "修图", "美图", "醒图", "剪映", "剪辑",
            "滤镜", "壁纸", "P图", "抠图", "画板", "设计", "海报", "库乐队",
            "可立拍", "摄影",
        ),
    ),
    CategoryRule(
        name="游戏",
        bundle_keywords=(
            "steam", "taptap", "mihoyo", "hoyoverse", "yuanshen", "genshin",
            "sgame", "pubg", "netease.g", "supercell", "roblox", "minecraft",
            "riotgames", "blizzard", "nintendo", "playstation", "xbox",
            "epicgames", "unity", "game",
        ),
        name_keywords=(
            "游戏", "王者", "原神", "崩坏", "绝区零", "和平精英", "金铲铲",
            "英雄联盟", "飞车", "Steam", "TapTap", "桌游", "棋牌", "麻将", "斗地主",
            "狼人杀", "剧本杀", "Switch", "PlayStation", "Xbox",
        ),
    ),
    CategoryRule(
        name="开发与工具",
        bundle_keywords=(
            "testflight", "developer", "github", "gitlab", "termius",
            "shadowrocket", "stash", "surge", "quantumult", "loon", "clash",
            "v2ray", "wireguard", "tailscale", "zerotier", "cloudflare",
            "1password", "bitwarden", "authenticator", "otp", "shortcuts",
            "documentsapp", "calculator", "compass", "measure", "voicememos",
            "findmy", "bridge", "preferences", "supportapp", "tips",
            "mobileaddressbook", "mobilestore", "appstore", "speedtest",
            "bark", "push", "proxyman", "charles", "postman",
        ),
        name_keywords=(
            "工具", "设置", "查找", "文件", "计算器", "指南针", "测距",
            "语音备忘", "快捷指令", "提示", "支持", "联系人", "时钟", "闹钟",
            "密码", "验证器", "认证", "测速", "抓包", "终端", "SSH", "代理",
            "节点", "加速", "VPN", "TestFlight", "Developer", "Watch",
            "App Store", "iTunes", "WiFi", "蓝牙", "遥控", "打印",
        ),
    ),
]


def get_app_id(item: dict[str, Any]) -> str:
    return item.get("bundleIdentifier") or item.get("displayIdentifier") or ""


def categorize_app(item: dict[str, Any]) -> str:
    """Assign a category folder name to an app icon dict."""
    bundle_id = get_app_id(item).lower()
    name = (item.get("displayName") or "").lower()

    for rule in CATEGORY_RULES:
        for kw in rule.bundle_keywords:
            if kw in bundle_id:
                return rule.name
        for kw in rule.name_keywords:
            if kw.lower() in name:
                return rule.name
    return "其他应用"


def extract_all_items(state: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract (dock_apps, other_apps, widgets) from a raw SpringBoard icon state."""
    dock_apps: list[dict[str, Any]] = []
    other_apps: list[dict[str, Any]] = []
    widgets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _collect(items: list[Any], target: list[dict[str, Any]]) -> None:
        for item in items:
            if is_folder(item):
                for subpage in item.get("iconLists", []):
                    _collect(subpage, target)
            elif is_widget(item):
                widgets.append(copy.deepcopy(item))
            elif is_app_icon(item):
                app_id = get_app_id(item)
                key = app_id or f"__anon_{item.get('displayName', '')}_{len(seen_ids)}"
                if key not in seen_ids:
                    seen_ids.add(key)
                    target.append(copy.deepcopy(item))

    if state:
        _collect(state[0], dock_apps)
        for page in state[1:]:
            _collect(page, other_apps)

    return dock_apps, other_apps, widgets


def make_folder(name: str, apps: list[dict[str, Any]], per_subpage: int = 9) -> dict[str, Any]:
    """Construct a SpringBoard-compatible folder dict with 3x3 subpages."""
    subpages = [apps[i : i + per_subpage] for i in range(0, len(apps), per_subpage)]
    if not subpages:
        subpages = [[]]
    return {
        "displayName": name,
        "listType": "folder",
        "iconLists": subpages,
    }


def build_organized_layout(
    current_state: list[Any],
    *,
    keep_dock: bool = True,
    page1_max_apps: int = 16,
    keep_widgets: bool = False,
    use_itunes_lookup: bool = True,
    use_saved_rules: bool = False,
) -> list[Any]:
    """Build a clean organized SpringBoard layout from the device's current state."""
    from homecoming.catalog import lookup_app_genres, map_genre_to_category
    from homecoming.rules import load_user_rules

    dock_apps, other_apps, widgets = extract_all_items(current_state)

    if not keep_dock:
        other_apps = dock_apps + other_apps
        dock_apps = []

    by_id: dict[str, dict[str, Any]] = {}
    for app in other_apps:
        aid = get_app_id(app)
        if aid:
            by_id[aid] = app

    saved_rules = load_user_rules() if use_saved_rules else None
    saved_map: dict[str, str] = (saved_rules or {}).get("bundleToFolder", {})
    saved_order: list[str] = (saved_rules or {}).get("folderOrder", [])
    saved_page1: list[str] = (saved_rules or {}).get("page1Pinned", [])

    page1: list[Any] = []
    picked_ids: set[str] = set()

    if saved_rules and saved_page1:
        for pid in saved_page1:
            if len(page1) >= page1_max_apps:
                break
            if pid in by_id and pid not in picked_ids:
                page1.append(by_id[pid])
                picked_ids.add(pid)
    else:
        for priority_id in PAGE1_PRIORITY_BUNDLES:
            if len(page1) >= page1_max_apps:
                break
            if priority_id in by_id:
                page1.append(by_id[priority_id])
                picked_ids.add(priority_id)

    # Pre-fetch App Store genres for unknown apps when enabled
    catalog_cache: dict[str, dict[str, Any]] = {}
    if use_itunes_lookup:
        unknown_ids = [
            get_app_id(a)
            for a in other_apps
            if get_app_id(a)
            and get_app_id(a) not in picked_ids
            and get_app_id(a) not in saved_map
            and categorize_app(a) == "其他应用"
        ]
        if unknown_ids:
            catalog_cache = lookup_app_genres(unknown_ids)

    buckets: dict[str, list[dict[str, Any]]] = {}
    for fname in saved_order:
        buckets.setdefault(fname, [])
    for rule in CATEGORY_RULES:
        buckets.setdefault(rule.name, [])
    buckets.setdefault("其他应用", [])

    for app in other_apps:
        aid = get_app_id(app)
        if aid and aid in picked_ids:
            continue
        if aid and aid in saved_map:
            cat = saved_map[aid]
        else:
            cat = categorize_app(app)
            if cat == "其他应用" and aid in catalog_cache:
                mapped = map_genre_to_category(catalog_cache[aid].get("genres", []))
                if mapped:
                    cat = mapped
        buckets.setdefault(cat, []).append(app)

    folders: list[dict[str, Any]] = []
    for cat_name, cat_apps in buckets.items():
        if not cat_apps:
            continue
        cat_apps.sort(key=lambda a: (a.get("displayName") or "").lower())
        folders.append(make_folder(cat_name, cat_apps))

    new_state: list[Any] = [dock_apps]
    if page1:
        new_state.append(page1)

    if folders:
        for i in range(0, len(folders), 20):
            new_state.append(folders[i : i + 20])

    if keep_widgets and widgets:
        new_state.append(widgets)

    return new_state


def summarize_layout(state: list[Any]) -> dict[str, Any]:
    """Return a JSON-friendly summary of a SpringBoard layout for UI display."""
    pages_summary = []
    total_apps = 0
    total_folders = 0
    total_widgets = 0

    for idx, page in enumerate(state):
        items_out = []
        for item in page:
            if is_folder(item):
                total_folders += 1
                sub_apps = []
                for sub in item.get("iconLists", []):
                    for a in sub:
                        if is_app_icon(a):
                            total_apps += 1
                            sub_apps.append(
                                {
                                    "type": "app",
                                    "bundleId": get_app_id(a),
                                    "name": a.get("displayName") or get_app_id(a),
                                }
                            )
                items_out.append(
                    {
                        "type": "folder",
                        "name": item.get("displayName") or "文件夹",
                        "count": len(sub_apps),
                        "apps": sub_apps,
                    }
                )
            elif is_widget(item):
                total_widgets += 1
                items_out.append(
                    {
                        "type": "widget",
                        "name": item.get("displayName") or "小组件",
                        "gridSize": item.get("gridSize", "small"),
                    }
                )
            elif is_app_icon(item):
                total_apps += 1
                items_out.append(
                    {
                        "type": "app",
                        "bundleId": get_app_id(item),
                        "name": item.get("displayName") or get_app_id(item),
                    }
                )
        pages_summary.append(
            {
                "index": idx,
                "label": "Dock" if idx == 0 else f"第 {idx} 页",
                "items": items_out,
            }
        )

    return {
        "totalApps": total_apps,
        "totalFolders": total_folders,
        "totalWidgets": total_widgets,
        "totalPages": max(0, len(state) - 1),
        "pages": pages_summary,
    }
