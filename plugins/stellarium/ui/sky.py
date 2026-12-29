"""Stellarium 本机协议。界面与工具共用，拒绝任意地址、脚本或动作名。"""

from __future__ import annotations

import base64
import configparser
import http.client
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

BODIES = {
    "月球": "Moon", "月亮": "Moon", "太阳": "Sun", "水星": "Mercury", "金星": "Venus",
    "火星": "Mars", "木星": "Jupiter", "土星": "Saturn", "天王星": "Uranus",
    "海王星": "Neptune", "北极星": "Polaris", "天狼星": "Sirius", "织女星": "Vega",
    "牛郎星": "Altair", "仙女座星系": "M31", "猎户座大星云": "M42", "昴星团": "M45",
}
CITIES = {
    "南京": "Nanjing", "北京": "Beijing", "上海": "Shanghai", "广州": "Guangzhou",
    "深圳": "Shenzhen", "杭州": "Hangzhou", "苏州": "Suzhou (Jiangsu)", "成都": "Chengdu",
    "重庆": "Chongqing", "武汉": "Wuhan", "西安": "Xi'an", "天津": "Tianjin",
    "青岛": "Qingdao", "拉萨": "Lhasa", "昆明": "Kunming", "长沙": "Changsha",
    "香港": "Hong Kong", "台北": "Taipei", "东京": "Tokyo", "首尔": "Seoul",
    "纽约": "New York City", "巴黎": "Paris, Western Europe", "伦敦": "London, Northern Europe",
    "悉尼": "Sydney, Australasia", "新加坡": "Singapore",
}
LAYERS = {
    "星座线": "actionShow_Constellation_Lines", "星座名": "actionShow_Constellation_Labels",
    "大气": "actionShow_Atmosphere", "地景": "actionShow_Ground",
    "星座绘图": "actionShow_Constellation_Art", "赤道网格": "actionShow_Equatorial_Grid",
    "桌面界面": "actionToggle_GuiHidden_Global",
}
HEADINGS = {"北": 0, "东": 90, "南": 180, "西": 270, "天顶": 0}
TOUR = ("月球", "金星", "火星", "木星", "土星", "北极星", "天狼星", "织女星", "牛郎星",
        "仙女座星系", "猎户座大星云", "昴星团")
FIELDS = ("name", "localized-name", "designations", "object-type", "altitude", "azimuth",
          "vmag", "above-horizon", "rise", "transit", "set", "iauConstellation", "raJ2000", "decJ2000")
REALM = 'Basic realm="Stellarium remote control"'


class Offline(RuntimeError):
    pass


def number(raw, low, high, label):
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not low <= raw <= high:
        raise ValueError(f"{label}应为 {low} 到 {high} 之间的数值。")
    return raw


def julian(moment):
    if moment == "now":
        moment = datetime.now(timezone.utc)
    else:
        try:
            moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("日期须包含时区，如 2024-08-12T21:00:00+08:00。") from None
    if moment.tzinfo is None:
        raise ValueError("请指定 UTC 偏移或 Z，避免把异地时间当作本机时间。")
    return moment.timestamp() / 86400 + 2440587.5


def text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 120 or not value.isprintable():
        raise ValueError("请输入有效的天体或地名。")
    return value.strip()


def observation(state):
    loc, clock, body = state["location"], state["time"], state["object"]
    title = body.get("localized-name") or body.get("name") or body.get("designations") or "自由视角"
    lines = [f"Stellarium · {title}", f"{loc['name']}  {loc['latitude']:.4f}°, {loc['longitude']:.4f}°",
             f"模拟时刻 {clock['utc']}（UTC） · 视场 {state['fov']:.2f}°"]
    if body:
        for key, label in (("altitude", "高度角"), ("azimuth", "方位角"), ("vmag", "视星等")):
            if isinstance(body.get(key), (int, float)):
                lines.append(f"{label} {body[key]:.2f}" + ("" if key == "vmag" else "°"))
        if "above-horizon" in body:
            lines.append("地平线以上" if body["above-horizon"] else "地平线以下")
    return "\n".join(lines)


class Sky:
    def __init__(self, read, data):
        if not callable(read) or not data:
            raise RuntimeError("请检查插件配置和数据目录权限。")
        self.root = Path(data).absolute() / "plugin_data" / "stellarium"
        raw = str(read("port", 8090)).strip()
        if not raw.isdecimal() or not 1 <= int(raw) <= 65535:
            raise ValueError("端口应为 1 到 65535 的整数。")
        self.port = int(raw)
        self.profile = self.root / str(self.port)
        self.password = read("password", "") or ""
        self.executable = str(read("executable", "") or "").strip()
        self.auth = ""
        self.managed = False
        self.verified = False

    def _session_key(self):
        cfg = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cfg.read(self.profile / "config.ini", encoding="utf-8-sig")
            section = cfg["RemoteControl"]
            if section.getint("port") == self.port and section.getboolean("use_password"):
                return section.get("password", "")
        except (KeyError, OSError, ValueError, configparser.Error):
            pass
        return ""

    def _request(self, path, params=None, *, post=False):
        if not self.verified and (post or path != "main/status"):
            raise RuntimeError("请先连接 Stellarium。")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8 if self.auth or self.verified else 3)
        query = urlencode(params or {})
        url = "/api/" + path + ("?" + query if query and not post else "")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if self.auth:
            headers["Authorization"] = self.auth
        try:
            conn.request("POST" if post else "GET", url, query if post else None, headers)
            with conn.getresponse() as res:
                if res.status == 401 and res.getheader("WWW-Authenticate") == REALM:
                    raise PermissionError("Stellarium 需要密码，请在连接设置中核对。")
                if res.status == 404 and path == "objects/info":
                    return {}
                if res.status != 200:
                    raise RuntimeError(f"本机服务返回 HTTP {res.status}，请核对端口和操作。")
                data = res.read(2_000_001)
        except PermissionError:
            raise
        except ConnectionRefusedError:
            self.verified = False
            raise Offline(f"未连接 · 本机 {self.port} 端口没有服务。") from None
        except (OSError, http.client.HTTPException):
            raise RuntimeError("星图服务没有正常响应，请检查端口或稍后刷新。") from None
        finally:
            conn.close()
        if len(data) > 2_000_000:
            raise RuntimeError("返回内容过大，请缩小检索范围。")
        if data.strip() == b"ok":
            return True
        if data.startswith((b"no current selection", b"object name not found")):
            return {}
        try:
            return json.loads(data)
        except (UnicodeError, ValueError):
            raise RuntimeError("当前端口没有返回有效的 Stellarium 数据。") from None

    def connect(self):
        self.auth = ""
        self.managed = self.verified = False
        try:
            status = self._request("main/status")
        except PermissionError:
            own = self._session_key()
            for key in dict.fromkeys((own, self.password)):
                if not key:
                    continue
                self.auth = "Basic " + base64.b64encode((":" + key).encode()).decode()
                try:
                    status = self._request("main/status")
                    self.managed = key == own
                    break
                except PermissionError:
                    continue
            else:
                raise
        self._validate(status)
        self.verified = True
        return status

    @staticmethod
    def _validate(state):
        try:
            loc, clock = state["location"], state["time"]
            if (isinstance(clock["utc"], str) and isinstance(loc["name"], str)
                    and all(math.isfinite(x) for x in (clock["jday"], clock["timerate"], loc["latitude"],
                                                       loc["longitude"], state["view"]["fov"]))):
                return
        except (KeyError, TypeError, ValueError):
            pass
        raise RuntimeError("端口已被其他服务占用，未识别到 Stellarium。")

    def snapshot(self):
        state = self._request("main/status", {"actionId": -2})
        self._validate(state)
        actions = state.get("actionChanges", {}).get("changes", {})
        view = self._request("main/view", {"coord": "j2000"})["j2000"]
        obj = self.body()
        return dict(location=state["location"], time=state["time"], fov=state["view"]["fov"],
                    direction=view, object=obj, layers={k: actions[v] for k, v in LAYERS.items() if v in actions})

    def body(self, target=""):
        args = {"format": "json"}
        if target:
            args["name"] = BODIES.get(target, text(target))
        result = self._request("objects/info", args)
        if not isinstance(result, dict):
            raise RuntimeError("天体信息格式异常。")
        return {k: result[k] for k in FIELDS if k in result}

    def search(self, query, city=False):
        value = text(query)
        if city:
            name = CITIES.get(value, value)
            results = self._request("locationsearch/search", {"term": "*" + name + "*"})
            if not isinstance(results, list):
                raise ValueError("地点查询失败。")
            return sorted(results, key=lambda x: x.split(",")[0].casefold() != name.casefold())[:30]
        results = self._request("objects/find", {"str": value})
        exact = [BODIES.get(value, value)] if self.body(value) else []
        return list(dict.fromkeys(exact + results))[:30]

    def tour(self, cancel=None):
        """只列本次查询确实高于地平线的精选目标，能见度仍受天气和光照影响。"""
        candidates = []
        for name in TOUR:
            if cancel and cancel.is_set():
                raise InterruptedError
            info = self.body(name)
            if info.get("altitude", -90) > 0 and info.get("above-horizon", True):
                candidates.append({"target": name, "altitude": round(info["altitude"], 2),
                                   "azimuth": round(info["azimuth"], 2)})
        return sorted(candidates, key=lambda x: -x["altitude"])

    def _post(self, path, **params):
        return self._request(path, params, post=True)

    def set_view(self, *, target=None, city=None, moment=None, fov=None, running=None, coordinates=None, heading=None):
        """先检查所有参数和星表匹配，再按地点、时间、视角依次提交。"""
        if fov is not None:
            number(fov, 0.01, 180, "视场角")
        if running is not None and type(running) is not bool:
            raise ValueError("时间播放状态须为布尔值。")
        if heading is not None and (heading not in HEADINGS or target):
            raise ValueError("朝向可选北、东、南、西、天顶，不能同时指定天体。")
        jd = julian(moment) if moment is not None else None
        if target:
            target = BODIES.get(target, text(target))
            if not self.body(target):
                raise ValueError("未找到天体。请试试木星、北极星、M31 或英文名称。")
        location = {}
        if coordinates is not None:
            if city or not isinstance(coordinates, (tuple, list)) or len(coordinates) != 2:
                raise ValueError("请单独提供纬度、经度两个数值。")
            location = dict(latitude=number(coordinates[0], -90, 90, "纬度"),
                            longitude=number(coordinates[1], -180, 180, "经度"),
                            planet="Earth", name="DriFox", altitude=0)
        elif city:
            city = text(city)
            name = CITIES.get(city, city).casefold()
            results = self.search(city, True)
            matches = [r for r in results if name in (r.split(",")[0].casefold(), r.casefold())]
            if len(matches) != 1:
                raise ValueError("请选定完整地点：" + ("、".join(results[:4]) or "未找到，试试英文地名或坐标。"))
            location["id"] = matches[0]
        if location:
            self._post("location/setlocationfields", **location)
        clock = {}
        if jd is not None:
            clock["time"] = jd
            if running is None:
                running = moment == "now"
        if running is not None:
            clock["timerate"] = 1 / 86400 if running else 0
        if clock:
            self._post("main/time", **clock)
        if target and self._post("main/focus", target=target, mode="center") is not True:
            raise RuntimeError("天体未能居中，请刷新后再试。")
        if heading:
            # Stellarium 的水平直角坐标以正南为 +X、正东为 +Y。
            az = math.radians(HEADINGS[heading])
            alt = math.radians(89.95 if heading == "天顶" else 25)
            vector = [-math.cos(az)*math.cos(alt), math.sin(az)*math.cos(alt), math.sin(alt)]
            self._post("main/focus")
            self._post("main/view", altAz=json.dumps(vector))
        if fov is not None:
            self._post("main/fov", fov=fov)

    def toggle(self, label):
        self._post("stelaction/do", id=LAYERS[label])

    def restore(self, state):
        loc = state["location"]
        # 只回写经纬度会残留上个城市的行政区和时区，优先使用原星表地点。
        identifier = f"{loc['name']}, {loc.get('region', '')}"
        if loc.get("region") and identifier in self.search(identifier, True):
            self._post("location/setlocationfields", id=identifier)
        else:
            self._post("location/setlocationfields", **{k: loc[k] for k in
                       ("name", "latitude", "longitude", "planet", "altitude") if k in loc})
        clock = state["time"]
        self._post("main/time", time=julian("now") if clock.get("isTimeNow") else clock["jday"],
                   timerate=clock["timerate"])
        self._post("main/focus")
        self._post("main/view", j2000=state["direction"])
        self._post("main/fov", fov=state["fov"])
        name = state["object"].get("name") or state["object"].get("localized-name")
        if name:
            self._post("main/focus", target=name, mode="mark")
        current = self.snapshot()
        for key, value in state["layers"].items():
            if current["layers"].get(key, value) != value:
                self.toggle(key)


# Web 版使用自己的城市库、MJD 和弧度。所有命令在进入浏览器前做参数校验。
WEB_LAYERS = ("星座线", "星座名", "星座绘图", "大气", "地景", "赤道网格", "地平网格", "夜视")
COUNTRIES = {"香港": "HK", "台北": "TW", "东京": "JP", "首尔": "KR", "纽约": "US", "巴黎": "FR",
             "伦敦": "GB", "悉尼": "AU", "新加坡": "SG"}


def web_place(value):
    name = text(value)
    if name not in CITIES:
        result = {"name": name.split(",")[0].strip()}
        if "," in name:
            result["id"] = name
        return result
    found = {"name": CITIES[name].split(",")[0].split(" (")[0], "label": name, "code": COUNTRIES.get(name, "CN")}
    if name in ("西安", "苏州"):
        found["region"] = "Shaanxi" if name == "西安" else "Jiangsu"
    return found


def web_command(action, params):
    if action in ("objects", "info"):
        name = text(params.get("keyword"))
        return {"keyword": BODIES.get(name, name)}
    if action == "cities":
        return {"city": web_place(params.get("keyword"))}
    if action == "tour":
        return {"names": [[k, BODIES[k]] for k in TOUR]}
    if action in ("open", "status", "restore"):
        return {}
    if action != "view":
        raise ValueError("不支持的星图操作。")
    data = {}
    if params.get("target") is not None:
        name = text(params["target"])
        data["target"] = BODIES.get(name, name)
    if params.get("city") is not None:
        data["city"] = web_place(params["city"])
    coords = params.get("coordinates")
    if coords is not None:
        if "city" in data or not isinstance(coords, (list, tuple)) or len(coords) != 2:
            raise ValueError("请单独提供纬度、经度两个数值。")
        data["coordinates"] = [number(coords[0], -90, 90, "纬度"), number(coords[1], -180, 180, "经度")]
    if params.get("fov") is not None:
        data["fov"] = number(params["fov"], 0.01, 180, "视场角")
    heading = params.get("heading")
    if heading is not None:
        if not isinstance(heading, str) or heading not in HEADINGS or "target" in data:
            raise ValueError("朝向可选北、东、南、西、天顶，不能同时指定天体。")
        data["heading"] = [HEADINGS[heading], 89.95 if heading == "天顶" else 25]
    moment, running = params.get("moment"), params.get("running")
    if moment is not None:
        data["mjd"] = "now" if moment == "now" else julian(moment) - 2400000.5
        if running is None:
            running = moment == "now"
    if running is not None:
        if type(running) is not bool:
            raise ValueError("时间播放状态须为布尔值。")
        data["running"] = running
    layers = params.get("layers")
    if layers is not None:
        if not isinstance(layers, dict) or not all(k in WEB_LAYERS and type(v) is bool for k, v in layers.items()):
            raise ValueError("请提供可用的图层名称和布尔值。")
        if layers:
            data["layers"] = dict(layers)
    if not data:
        raise ValueError("请指定至少一项导览参数。")
    return data
