"""Two-stage task replies: an instant, short, varied acknowledgement before real work.

Used by the chat panel (shown + spoken immediately) and DialogueService (kept as
`ackText` in history). Heuristics are intentionally conservative for direct
replies: casual chat, direct knowledge/capability questions and "only reply ..."
tests do not get a pre-ack. For tasks, status/inventory reports and requests to
check/query/report, an instant ack is emitted. There is deliberately no delayed
guess-ack for plain questions: saying "我去确认一下/让我想一想" for a question
that does not need tool work feels wrong and can overlap later speech.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass


@dataclass(frozen=True)
class PreAck:
    text: str
    kind: str
    category: str


ACK_TEMPLATES: dict[str, list[str]] = {
    "robot": [
        "好呀，我这就用小身体去看看～",
        "收到，我去用小身体瞅一眼，马上回来～",
        "好的，我先帮她看看，稍等我一下～",
    ],
    "navigate": [
        "好呀，我这就慢慢过去～",
        "收到，我看看路，慢慢走过去～",
        "好的，我朝那边过去，稍等我一下～",
    ],
    "remember": [
        "好呀，我记在小本本上啦～",
        "收到，我把这里好好记住～",
        "好，我记住啦，下次就能找到～",
    ],
    "home": [
        "好的，我这就帮你弄～",
        "收到，我去帮你调一下，稍等～",
        "好呀，我这就去操作，马上告诉你～",
    ],
    "query": [
        "好呀，我去帮你查一下，稍等～",
        "收到，我先看看情况，马上回来～",
        "好的，我这就去确认一下～",
    ],
    "generic": [
        "好的，我这就去办，稍等～",
        "收到，交给我吧，做完马上告诉你～",
        "好呀，我先去处理，很快回来～",
    ],
}


# Fixed, TTS-friendly phrases with no markdown/emoji; pre-cached by tools/warm_ack_voice.py.
def all_ack_phrases() -> list[str]:
    seen: list[str] = []
    for items in ACK_TEMPLATES.values():
        for s in items:
            if s not in seen:
                seen.append(s)
    return seen


_NO_ACK_CONSTRAINT = re.compile(
    r"(只回复|只回答|只做|只要回答|只用回答|不要多说|别多说|不要说多余|不要回复其他|不要解释|直接回答|直接说答案|一个字|两个字|三个字|"
    r"别说话|不要说话|安静|别出声|不用回复|不必回复|不要回应|无需回复)"
)

_CAPABILITY_QUESTION = re.compile(
    r"^(你会|你能不能|你能|你可以|可不可以|能不能|你会不会|你有.*吗|你是不是|你怎么|为什么|为啥|怎么才能|如何|要不要|是不是)"
)

_SIMPLE_CHAT = re.compile(
    r"^(你好|您好|嗨|hi|hello|哈喽|早上好|早安|午安|下午好|晚上好|晚安|在吗|在不在|谢谢|谢谢你|多谢|辛苦了|好的|好吧|嗯|嗯嗯|哦|ok|收到|明白|知道了|不错|厉害|真棒|哈哈+|嘿嘿|你好呀|早|拜拜|再见|回头见|"
    r"你在干嘛|你在做什么|吃了吗|吃过了吗|睡了吗|想我了吗|你喜欢我吗|你叫什么|你是谁|你几岁|你多大|你会什么|你还好吗|你在哪|想聊聊天|陪我聊聊|抱抱|亲亲|摸摸头)"
    r"[\s，,。.!！?？~～呀啊呢吧啦哈哦]*$",
    re.I,
)

_SIMPLE_FACT = re.compile(
    r"^(现在几点|几点了|今天几号|今天几月几号|今天星期几|星期几了|今天周几|现在是什么时间|北京时间几点)[\s，,。.!！?？]*$"
)

# Questions about her own capabilities/persona should be answered directly, not "I'll go check".
_SELF_INFO = re.compile(
    r"((介绍一下|说说|讲讲|告诉我|说一下|聊聊)\s*(你(自己)?|鲸鲸)(的)?(功能|能力|是谁|名字|设定|性格|喜好|会什么|能做什么)?)|"
    r"((你的|你自己的|鲸鲸的)\s*(功能|能力|名字|设定|性格|喜好|会什么|能做什么))"
)

_REMEMBER = re.compile(r"(记住这里|记住这个地方|记住这个位置|记一下这里|把这里记|记下这里|这个地方叫|这里叫|这里就是|记个位置|记一个地方)")
_REMEMBER_ACTION = re.compile(r"(记住|记一下|记下来|帮我记|别忘了|记录下来)")

_NAV_TARGET = re.compile(r"(书桌|客厅|卧室|厨房|阳台|门口|卫生间|洗手间|桌子|沙发|床边|窗边|这里|那里|这边|那边|回去|回来|原点|起点)")
_NAV_VERB = re.compile(r"(去|到|走到|前往|移动到|过来|回去|回来|靠过去|挪到|走到|带我去|领我去)")
_NAV_DIRECT = re.compile(r"(前进|后退|退后|往前|向后|左转|右转|转个身|转一圈|掉头|过来这边|到这边来|到那里去|到.*去)")

_BODY = re.compile(r"(小身体|机器狗|身体|摄像头|拍张照|拍个照|拍照|留影|扫描|找找人|看看外面|看看周围|看她在看|识别.*(人|脸))")

# 家居/家里设备：既包含规范写法，也兼容“家具/家电/家里/全屋/智能设备”等口语和常见误写。
_HOME = re.compile(
    r"(插座|开关|灯光?|台灯|吊灯|空调|风扇|窗帘|加湿器|空气净化|扫地机|电视|投影|热水器|温度|湿度|亮度|色温|风速|音量|音乐|播放|暂停|歌|"
    r"家居|家具|家电|全屋|家里|家中|室内|智能设备|设备清单|(家里的|家中的|全屋的).{0,4}设备|ha\b)",
    re.I,
)
_HOME_ACTION = re.compile(r"(打开|开启|关闭|关掉|关上|开一下|关一下|开个|调成|调到|调整|调高|调低|调亮|调暗|调一下|设置|设成|设到|切换|启动|停止|放首|放一首|来一首|播一首|小声点|大声点|开灯|关灯|关空调|开空调)")

_QUERY = re.compile(
    r"(查一下|查下|查查|查询|查看|检查|确认一下|核对一下|看看.*(状态|情况|电量|温度|湿度|在干嘛|有没有|在哪|开着|关着|哪些|有什么|有哪些)|"
    r"状态|电量|温度|湿度|在干嘛|睡着了吗|开着吗|关着吗|有没有人|是什么状态|怎么样了)"
)

# 较广义的“查询/汇报/清点”动词 + 对象词：覆盖“汇报下我的家具情况”“盘点一下家里的智能设备”等说法。
_QUERY_VERB = re.compile(
    r"(查一下|查下|查查|查询|查看|检查|看看|看一下|看下|确认一下|确认下|核对一下|核对下|盘点|清点|统计|汇总|汇报|报告|"
    r"列一下|列下|列出|列个|了解一下|了解一下|说说|说一下|讲讲|讲一下|总结一下|总结下|梳理一下|梳理下|介绍一下|介绍下|说明一下|说明下|讲解一下|讲解下)"
)
_QUERY_NOUN = re.compile(
    r"(情况|状态|清单|列表|设备|家具|家居|家电|家里|家中|全屋|室内|房间|房子|数据|信息|进度|结果|配置|环境|库存|文件|目录|项目|代码|"
    r"电量|温度|湿度|亮度|风速|色温|天气|开了|开着|关着|哪些|有什么|有哪些|多少|几个|怎么样|都有啥|都有什么|布置)"
)
_INVENTORY_QUESTION = re.compile(
    r"((家里|家中|全屋|室内|房间|房子|家具|家居|家电|设备|灯|插座|空调|风扇|窗帘|温度|湿度).{0,14}"
    r"(怎么样|情况|状态|哪些|有什么|有哪些|多少|几|清单|列表|都有啥|都有什么|开着|关着|布置))"
    r"|((有哪些|有什么|哪些|多少|几个|都有啥|都有什么).{0,10}(设备|家具|家居|家电|灯|插座|空调|风扇|窗帘|房间))"
)

_GENERIC_TASK = re.compile(
    r"(帮我|帮忙|请你|请帮|麻烦你|麻烦帮|麻烦|替我|给我|去办|处理|整理|做一个|做个|写一个|写个|改一下|改改|修一下|修一修|"
    r"测试一下|测一下|试一下|跑一下|启动|停止|安装|卸载|搜一下|搜索|读一下|读读|念一下|总结|翻译|规划|安排|"
    r"告诉.*(?:怎么|一下|是否)|汇报一下|报告一下|盘点一下|清点一下|统计一下|汇总一下|核对一下|检查一下|分析一下|对比一下|列一下|列个|梳理一下)"
)

# 命令式开头/带“一下/下/吧”的动作请求（不含“介绍一下你的功能”这类自身知识问题，已由 _SELF_INFO 排掉）。
_ACTION_VERB = (
    r"(打开|开启|关闭|关掉|关上|查|查询|查看|检查|核对|确认|看看|看一下|看下|查一下|查查|盘点|清点|统计|汇总|汇报|报告|"
    r"整理|梳理|列一下|列下|列出|列个|分析|对比|计算|算一下|处理|规划|安排|测试|运行|跑一下|启动|停止|播放|暂停|搜索|搜一下|"
    r"找一下|查找|翻译|总结|写一个|写个|改一下|修一下|设置|调整|调成|调到|安装|清理|删除|复制|移动|重命名|提取|生成|制作|导出|导入|"
    r"截图|打印|读取|读一下|念一下|介绍一下|说明一下|讲解一下|排查|调试|修复|优化|实现|重构|部署|编译|汇报一下|报告一下|盘点一下)"
)
_IMPERATIVE_START = re.compile(r"^(请|麻烦|麻烦你)?\s*" + _ACTION_VERB)
_IMPERATIVE_SOFT = re.compile(_ACTION_VERB + r"[^，。！？,.!?]{0,12}(一下|下|吧|呗|好吗|可以吗|行吗)")
_REQUEST_SOFT = re.compile(r"(帮我|帮忙|请你|请帮|麻烦你|麻烦帮|替我|给我|请把|把.{0,10}(打开|关闭|关掉|关|开|调|查|看|整理|放到|移到))")
_NAV_STRONG = re.compile(r"(过来|回去|回来|走过来|带我去|领我去|到.{0,10}(来|去)|去.{0,8}(那里|这里|那边|这边|吧|一趟|一下)?$)")
_SPEAK_OUT = re.compile(r"(对我说|跟我说|和我说|用小喇叭|说一下|说一句|告诉我)")

# 用户在任务进行中可直接喊停的短语（打字或语音转写均适用；锚定整句避免误伤普通聊天）。
_STOP_COMMAND = re.compile(
    r"^(好了|好啦|快|先|马上|赶紧|请你|请|你)?[，,\s]*"
    r"(停下|停一下|停一停|停止|停吧|停|打住|别做了|别干了|不要做了|不用做了|别弄了|不要弄了|别查了|不用查了|别找了|不用找了|别写了|不用写了|别说了|不要说了|别忙了|不要忙了|先停|暂停一下|暂停|取消任务|取消一下|取消|算了|算了吧)"
    r"(呀|啊|吧|啦|了|哦|喔|一下|好吗|行吗)?[。.!！~～，,\s]*$"
)


def is_stop_command(raw_text: str) -> bool:
    """是不是让鲸鲸立刻停下手头任务的一句话（只用于正在执行任务时）。"""
    raw = _normalize(raw_text)
    if not raw or len(raw) > 24 or len(raw) < 1:
        return False
    return bool(_STOP_COMMAND.match(raw))


def _pick(category: str, raw: str, seed: str | int | None) -> str:
    items = ACK_TEMPLATES.get(category) or ACK_TEMPLATES["generic"]
    key = f"{raw}|{seed if seed is not None else ''}".encode("utf-8", "ignore")
    return items[zlib.crc32(key) % len(items)]


def _normalize(raw_text: str) -> str:
    return re.sub(r"\s+", " ", str(raw_text or "")).strip()


def plan_pre_ack(raw_text: str, seed: str | int | None = None) -> PreAck | None:
    """Return an instant short ack for actionable work, or None for casual/direct chat."""
    raw = _normalize(raw_text)
    if len(raw) < 2 or len(raw) > 600:
        return None
    if _NO_ACK_CONSTRAINT.search(raw):
        return None
    if _SIMPLE_CHAT.match(raw) or _SIMPLE_FACT.match(raw) or _SELF_INFO.search(raw):
        return None
    # "你会开灯吗？" 这类能力/知识问题不抢答，让正式回答直接回应。
    if _CAPABILITY_QUESTION.search(raw) and not re.search(r"(帮我|帮忙|请你|帮忙查|麻烦你|替我|给我)", raw):
        return None

    # 1) 记住地点/位置（“记住我喜欢吃苹果”不当作空间记住类别，走 query note）
    if _REMEMBER.search(raw) or (_REMEMBER_ACTION.search(raw) and not raw.endswith(("吗", "?", "？"))):
        if _NAV_TARGET.search(raw) or _REMEMBER.search(raw) or re.search(r"(这是哪|这里是|位置|地方|这里|这里叫)", raw):
            return PreAck(_pick("remember", raw, seed), "remember", "remember")
        if re.search(r"(记住|记一下|记下来|别忘了|记录下来)", raw):
            return PreAck(_pick("query", raw, seed), "query", "remember_note")

    # 2) 导航到某个已记的位置（问家里设备情况不算导航）
    nav_hit = False
    if _NAV_TARGET.search(raw) and _NAV_VERB.search(raw):
        nav_hit = True
    elif _NAV_DIRECT.search(raw) and not _BODY.search(raw):
        nav_hit = True
    if nav_hit and not _QUERY.search(raw) and not _INVENTORY_QUESTION.search(raw) and not (_HOME.search(raw) and re.search(r"(设备|家具|家居|家电|有哪些|有什么|清单|情况|状态|开着|关着)", raw)):
        return PreAck(_pick("navigate", raw, seed), "navigate", "navigate")

    # 3) 机器狗/小身体/视觉身体动作
    if _BODY.search(raw) or (re.search(r"(看看|看一下|拍|看下)", raw) and re.search(r"(人|脸|外面|周围|摄像头|照片)", raw)):
        if _SPEAK_OUT.search(raw) and not re.search(r"(看看|拍|检查|查|状态|电量|检测|扫描)", raw):
            return PreAck(_pick("generic", raw, seed), "generic", "speak_out")
        return PreAck(_pick("robot", raw, seed), "robot", "body")

    # 4) 家居设备动作（只有动作/调节；查询设备情况在下面走 query）
    if _HOME.search(raw) and _HOME_ACTION.search(raw):
        return PreAck(_pick("home", raw, seed), "home", "home")
    if _HOME_ACTION.search(raw) and re.search(r"(帮我|去|一下|吧|好吗|可以吗)", raw) and not _CAPABILITY_QUESTION.search(raw):
        return PreAck(_pick("home", raw, seed), "home", "home_generic")

    # 5) 查询 / 汇报 / 清点 / 查看情况（例：汇报下我的家具情况、盘点家里的智能设备、看看有哪些设备）
    query_hit = bool(_QUERY.search(raw))
    query_repeat = bool(re.search(r"(检查|复查|核对|确认|查看|查询|再看|重新看|再看看).{0,8}(一遍|一次|一回|一下|下)", raw))
    if query_repeat:
        query_hit = True
    if not query_hit:
        if _QUERY_VERB.search(raw) and (_QUERY_NOUN.search(raw) or _HOME.search(raw) or _NAV_TARGET.search(raw)):
            query_hit = True
        elif _INVENTORY_QUESTION.search(raw) and (_HOME.search(raw) or re.search(r"(设备|家具|家居|家电|灯|插座|空调|风扇|窗帘|房间|房子|家里|家中|全屋|室内)", raw)):
            query_hit = True
        elif re.search(r"^(查|看|检查|确认|核对|盘点|清点|统计|汇报|报告|列|查看|查询)", raw) and re.search(r"(一下|下|吧|呗|情况|状态|清单|列表|哪些|有什么|有哪些|多少|怎么样)", raw):
            query_hit = True
    if query_hit:
        if (
            query_repeat
            or re.search(r"(帮我|帮我看看|去|能不能|可以|请你|麻烦|看一下|看看|查一下|查查|汇报|报告|盘点|清点|统计|列出|列一下|查看|查询|确认|核对)", raw)
            or _HOME.search(raw)
            or _NAV_TARGET.search(raw)
            or re.search(r"(状态|情况|电量|温度|湿度|有哪些|有什么|哪些|清单|列表|开着|关着|有没有|是什么|怎么样|几度|多少|几个|哪里)", raw)
        ):
            return PreAck(_pick("query", raw, seed), "query", "query")

    # 6) 明确的请求式工作 / 命令式动作
    if _GENERIC_TASK.search(raw) or _IMPERATIVE_START.search(raw) or _IMPERATIVE_SOFT.search(raw):
        return PreAck(_pick("generic", raw, seed), "generic", "generic")
    if _NAV_STRONG.search(raw) and re.search(r"(帮我|请你|麻烦|替我|去|过来|回去|回来)", raw):
        return PreAck(_pick("generic", raw, seed), "generic", "generic")
    return None
