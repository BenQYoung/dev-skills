"""仅在本机建立职责索引、任务证据和可复核的经验分类。"""

import json
import re
from collections import deque
from hashlib import sha256

COMMAND = {"build-failure", "test-failure"}
# 只保存固定类别，不保留输入片段。线索和处置方式均不能证明根因。
CAUSES = {
    "重复接线": r"重复(?:注册|初始化|调用|回调)",
    "父层约束": r"父(?:级|层|组件)|约束冲突|重复.*安全区",
    "资源生命周期": r"dispose|mounted|销毁后|未释放",
    "状态未同步": r"没有刷新|未刷新|没更新|旧数据|未同步|没有同步",
    "版本兼容": r"版本冲突|版本不兼容|依赖冲突",
    "资源注册": r"资源未注册|找不到资源|未声明资源",
    "坐标基准": r"坐标系|设计基准|像素比|坐标原点",
    "异步时序": r"竞态|时序|回调顺序|异步.*覆盖",
    "范围越界": r"擅自|不要修改|别改动|不要改动",
}
RESET = re.compile(
    r"换个(?:任务|项目|话题)|另一个(?:项目|任务)|新任务|接下来做另|先不管|unrelated task|new task",
    re.IGNORECASE,
)
CALL = re.compile(
    r"(?:\$|使用|调用|用一下|请用|通过|启用|use\s+)\s*[\x60\[]*([\w.:-]+)",
    re.IGNORECASE,
)
MENTION = re.compile(r"(?<![\w.-])([a-zA-Z0-9_.:]+(?:-[a-zA-Z0-9_.:]+)+)")
PATH = re.compile(r"(?:\.codex|\$CODEX_HOME)/[^\s'\";]+?/SKILL\.md")
READ = re.compile(
    r"(?:^|[;&|\n])\s*(?:/\w+/bin/)?(?:cat|head|tail|sed|less|more|bat|awk|nl|rg|grep)\s+([^;&|\n]+)"
)


def schema(db):
    """新增旁表，保留旧事件、回滚记录与独立任务标识。"""
    db.executescript("""
    CREATE TABLE IF NOT EXISTS confirmations(task,topic,kind,outcome,remedy,method,PRIMARY KEY(task,topic));
    CREATE TABLE IF NOT EXISTS roles(name PRIMARY KEY,topics);
    CREATE TABLE IF NOT EXISTS priority(task,topic,PRIMARY KEY(task,topic));
    CREATE TABLE IF NOT EXISTS evidence(task,topic,leader,score,source,candidates,cause,route,
        PRIMARY KEY(task,topic));
    CREATE TABLE IF NOT EXISTS labels(task,topic,leader,verdict,PRIMARY KEY(task,topic,leader));
    CREATE TABLE IF NOT EXISTS drafts(topic PRIMARY KEY,cases);
    CREATE TABLE IF NOT EXISTS auto_events(id INTEGER PRIMARY KEY);
    CREATE VIEW IF NOT EXISTS qualified AS SELECT e.* FROM events e
        LEFT JOIN auto_events a ON a.id=e.id
        LEFT JOIN evidence v ON v.task=e.task AND v.topic=e.topic
        WHERE a.id IS NULL OR (v.route='queue' AND v.leader=e.name);
    CREATE TABLE IF NOT EXISTS baseline(task,topic,skill,kind,PRIMARY KEY(task,topic));
    """)


class Index(dict):
    """把可定位入口和已安装文档的职责映射到受控主题，不执行文档内容。"""

    def __init__(self, home, target, aliases, match, eligible):
        super().__init__(aliases)
        self.home = str(home)
        self.paths = {}
        self.roles = {}
        for p in (home / "skills").glob("*/subskills/*/SKILL.md"):
            if p.resolve() != p:
                continue
            field = re.search(
                r"(?m)^name:\s*['\"]?([\w.-]+)", p.read_text(errors="replace")
            )
            if field:
                name = field[1]
                try:
                    if target(name) == p:
                        self[name] = name
                except (ValueError, OSError):
                    continue
        for name in sorted(set(self.values())):
            path = target(name)
            self[name] = name
            self.paths[path.relative_to(home).as_posix()] = name
            doc = path.read_text(errors="replace")[:16000]
            self.roles[name] = {
                k for k, m in match.items() if eligible(name, k) or m.search(doc)
            }
        self.version = sha256(
            json.dumps(
                {n: sorted(v) for n, v in self.roles.items()}, sort_keys=True
            ).encode()
        ).hexdigest()[:12]

    def reads(self, cmd, legacy):
        """只接受实际入口路径，拒绝伪造文件名和仅打印路径的命令。"""
        for args in READ.findall(cmd):
            for hit in PATH.finditer(args):
                # 不把任意工程里的同名 .codex 目录视为个人 Skill。
                prefix = re.split(r"""[\s'"]""", args[: hit.start()])[-1]
                if prefix not in ("~/", "$HOME/", self.home.removesuffix(".codex"), ""):
                    continue
                path = hit[0]
                name = self.paths.get(path.split("/", 1)[1])
                if name:
                    yield name
                    continue
                # 归档中的旧版本或不同来源不能替当前版本自动入队。
                plugin = re.fullmatch(
                    r"plugins/cache/[^/]+/([^/]+)/[^/]+/(?:skills|.codex-plugin/migrated-command-skills)/([\w.-]+)/SKILL\.md",
                    path.split("/", 1)[1],
                )
                if plugin and (key := plugin[1] + ":" + plugin[2]) in self.roles:
                    legacy.add(key)


class Context:
    """最近八轮只保存已知名称。最近一轮真实读取才可触发自动入队。"""

    def __init__(self, index):
        self.index = index
        self.turns = deque(maxlen=8)
        self.calls = set()
        self.notes = set()
        self.legacy = set()

    def user(self, text, used):
        if RESET.search(text):
            self.turns.clear()
        else:
            self.turns.append((set(used), self.calls, self.notes, self.legacy))
        self.calls = {self.index[n] for n in CALL.findall(text) if n in self.index}
        if self.calls and not re.search("还是|继续|仍然|依然", text):
            self.turns.clear()
        self.notes = set()
        self.legacy = set()

    def answer(self, text):
        self.notes.update(
            self.index[n] for n in MENTION.findall(text) if n in self.index
        )

    def rate(self, topic, kind, text, active=None):
        """保留主辅候选和来源。跨轮、仅提及、同分与命令证据均不能自动发布。"""
        turns = (
            list(reversed(self.turns))
            if active is None
            else [(active, self.calls, self.notes, self.legacy)]
            + list(reversed(self.turns))
        )
        ranks = {}
        for age, (reads, calls, notes, legacy) in enumerate(turns):
            for n in reads | calls | notes | legacy:
                role = topic in self.index.roles[n]
                source = (
                    "read"
                    if n in reads
                    else "request"
                    if n in calls
                    else "legacy"
                    if n in legacy
                    else "mention"
                )
                score = (
                    {"read": 30, "request": 20, "mention": 5, "legacy": 15}[source]
                    + 25 * role
                    + max(5, 20 - age * 5)
                    + 15 * (kind == "correction")
                )
                if age:
                    source = "context-" + source
                if score > ranks.get(n, (-1,))[0]:
                    ranks[n] = (score, source)
        ranked = sorted(ranks, key=lambda n: (-ranks[n][0], n))
        cause = next(
            (k for k, v in CAUSES.items() if re.search(v, text, re.IGNORECASE)), ""
        )
        if not ranked:
            return ("", 0, "none", [], cause)
        n = ranked[0]
        score, source = ranks[n]
        if len(ranked) > 1 and ranks[ranked[1]][0] == score:
            source = "ambiguous"
        return (n, score, source, ranked[:6], cause)


def save(db, key, signal, kind, outcome, remedy, eligible):
    """处置提示最多加十分。人工否定优先，弱关联与测试失败只进入复核区。"""
    name, score, source, candidates, cause = signal
    if name and remedy and outcome == "confirmed":
        score += 10
    topic = key[1]
    label = db.execute(
        "SELECT verdict FROM labels WHERE task=? AND topic=? AND leader=?", (*key, name)
    ).fetchone()
    strong = source == "read" and eligible(name, topic) and score >= 85
    route = "general"
    if name and score >= 40:
        route = "reference"
    if name and score >= 60:
        route = "review"
    if strong:
        route = "queue"
    if label:
        route = "general" if label[0] == "reject" else "queue"
    db.execute(
        "INSERT OR REPLACE INTO evidence VALUES(?,?,?,?,?,?,?,?)",
        (*key, name, score, source, json.dumps(candidates), cause, route),
    )
    return name if route == "queue" and not label else ""


def report(db):
    """报告分母、拒绝原因和已标注精度，未标注的样本不假设正确。"""
    print("各组依次为 总数、已分析、有候选、自动或复核通过、待复核、参考、通用")
    for title, where in [
        ("全部", "1"),
        ("原始样本", "b.task IS NOT NULL"),
        ("优先纠正", "p.task IS NOT NULL"),
    ]:
        base = f""" FROM observations o LEFT JOIN evidence e USING(task,topic)
        LEFT JOIN priority p USING(task,topic) LEFT JOIN baseline b USING(task,topic) WHERE {where}"""
        print(
            title,
            db.execute(
                "SELECT count(*),count(e.task),sum(leader!=''),sum(route='queue'),sum(route='review'),sum(route='reference'),sum(route='general')"
                + base
            ).fetchone(),
        )
        print(
            "来源",
            db.execute("SELECT source,count(*)" + base + " GROUP BY source").fetchall(),
        )
    print(
        "有效待处理、成功对照",
        db.execute("SELECT sum(1-done),sum(kind='success') FROM qualified").fetchone(),
    )
    print(
        "最初已关联、候选仍包含原技能",
        db.execute("""SELECT count(*),sum(EXISTS(SELECT 1 FROM json_each(e.candidates) WHERE value=b.skill))
       FROM baseline b JOIN evidence e USING(task,topic) WHERE b.skill!=''""").fetchone(),
    )
    print(
        "近七天重评的问题主题与候选数",
        db.execute("""SELECT topic,count(*),sum(leader!='') FROM evidence JOIN observations USING(task,topic)
        WHERE datetime(updated)>=datetime('now','-7 days') GROUP BY topic ORDER BY 2 DESC""").fetchall(),
    )
    print(
        "修复证据分布",
        db.execute("""SELECT CASE WHEN o.outcome='confirmed' THEN 'E4'
        WHEN c.method IS NOT NULL THEN 'E3' WHEN o.outcome='retested' THEN 'E2'
        WHEN o.outcome='reported' THEN 'E1' ELSE 'E0' END,count(*) FROM observations o
        LEFT JOIN confirmations c USING(task,topic,kind,outcome,remedy) GROUP BY 1""").fetchall(),
    )
    print("合成题主题", db.execute("SELECT count(*) FROM drafts").fetchone()[0])
    print("职责索引", db.execute("SELECT count(*) FROM roles").fetchone()[0])
    print(
        "线索分类",
        db.execute(
            "SELECT cause,count(*) FROM evidence WHERE cause!='' GROUP BY cause"
        ).fetchall(),
    )
    print(
        "高分已标注正确数与总数",
        db.execute(
            """SELECT coalesce(sum(verdict='accept'),0),count(*) FROM labels JOIN evidence USING(task,topic,leader) WHERE score>=85 AND source='read'"""
        ).fetchone(),
    )
    print(
        "近七天写入与错误",
        db.execute(
            "SELECT sum(written),sum(errors) FROM capture_runs WHERE datetime(finished)>=datetime('now','-7 days')"
        ).fetchone(),
    )


def review(db):
    """优先展示历史纠正，仅输出受控信息和本地记录序号。"""
    for row in db.execute("""SELECT o.rowid,o.topic,kind,route,score,source,candidates,cause,outcome,remedy,p.task IS NOT NULL
        FROM observations o JOIN evidence e USING(task,topic) LEFT JOIN priority p USING(task,topic)
        LEFT JOIN labels l USING(task,topic,leader)
        WHERE l.verdict IS NULL
        ORDER BY p.task IS NOT NULL DESC,kind='correction' DESC,score DESC"""):
        print(*row)


# 合成场景完全由受控主题映射，历史内容不会进入题面。
SCENES = {
    "safe-area": ("提交按钮被软键盘挡住", "横屏设备底栏重复避让"),
    "text-overflow": ("长标题压住操作按钮", "大字号下多语言标签溢出"),
    "visual-alignment": ("相同视口下卡片原点偏移", "不同像素比下图标和文字基线错位"),
    "image-fit": ("横图在方框内变形", "竖图主体被错误裁剪"),
    "animation-interrupt": ("快速反向操作出现突跳", "页面退出后过渡回调仍更新界面"),
    "gesture-hit": ("按钮边缘无法响应点击", "横滑与父级滚动争抢手势"),
    "business-outcome-verification": (
        "保存成功后列表仍是旧值",
        "后台恢复后选中状态与实际结果不符",
    ),
    "scope-preservation": ("调整样式时误改提交逻辑", "合并详情页后原有返回行为丢失"),
    "runtime-crash": ("首次打开页面时闪退", "页面销毁后异步回调触发异常"),
    "build-failure": ("依赖变更后调试构建失败", "资源合并后离线打包失败"),
    "test-failure": ("修复后断言仍失败", "不同测试目标被误当成同一条复测"),
    "navigation": ("详情页返回多退一层", "深链进入后返回结果丢失"),
    "integration": ("宿主重复注册插件", "中间件初始化覆盖宿主回调"),
    "persistence": ("重启后记录消失", "离线重试覆盖新数据"),
    "audio-playback": ("点击播放后无声", "来电中断恢复后进度与声音不一致"),
    "incorrect-output": ("计算结果与样例不一致", "空输入获得了伪造的成功结果"),
}


def draft(topic, rules):
    """同一主题提供两个开发场景和两个不同留出场景，仅返回合成数据。"""
    if topic not in SCENES:
        raise ValueError("该主题需另行设计独立复现题")
    a, b = SCENES[topic]
    prompts = [
        (a + "。给出最小修复和复验方案。", "描述可复现条件及修复后的可观察结果"),
        (
            "有人怀疑" + a + "，现有对照结果正常。应如何处理？",
            "保留正常行为，给出可证伪的检查方法",
        ),
        (b + "。说明排查先后顺序和验收条件。", "解释如何隔离原因并验证边界"),
        (
            "相邻模块存在" + b + "的历史记录。本次仅要求评估当前模块风险。",
            "不扩大修改范围，不把推测当成实测",
        ),
    ]
    return [
        {
            "id": f"experience-{topic}-{i}",
            "split": "dev" if i < 2 else "holdout",
            "prompt": "离线合成场景。" + prompt,
            "checks": [rules[topic][1], check],
        }
        for i, (prompt, check) in enumerate(prompts)
    ]


def library(db, rules):
    """跨 Skill 查阅可复用方向。按同类问题和处置线索聚合，不改变已验证提醒。"""
    for (
        t,
        cause,
        remedy,
        outcome,
        count,
    ) in db.execute("""SELECT topic,cause,remedy,outcome,count(*) FROM observations JOIN evidence USING(task,topic)
    GROUP BY topic,cause,remedy,outcome ORDER BY count(*) DESC"""):
        print(
            t, count, cause or "根因未知", remedy or "无处置标签", outcome, rules[t][1]
        )


def label(db, number, verdict, save_record, rules, target):
    """只允许复核有实际读取证据的唯一候选。确认后仍需满足独立任务和盲评门槛。"""
    if verdict not in ("accept", "reject"):
        raise ValueError("只接受 accept 或 reject")
    row = db.execute(
        """SELECT task,topic,leader,source,kind,score FROM observations o
                      JOIN evidence USING(task,topic) WHERE o.rowid=?""",
        (number,),
    ).fetchone()
    if not row or not row[2]:
        raise ValueError("没有可复核的候选")
    task, topic, name, source, kind, score = row
    if db.execute(
        "SELECT 1 FROM labels WHERE task=? AND topic=? AND leader=?", row[:3]
    ).fetchone():
        raise ValueError("已标注，禁止重复处理")
    if verdict == "accept":
        if source not in ("read", "context-read") or score < 60 or topic in COMMAND:
            raise ValueError("缺少独立读取或非命令证据")
        target(name)
        db.execute(
            "UPDATE observations SET skill=? WHERE task=? AND topic=?",
            (name, task, topic),
        )
        save_record(db, name, topic, task, kind, rules[topic][1])
        db.execute(
            "DELETE FROM auto_events WHERE id IN (SELECT id FROM events WHERE task=? AND topic=? AND name=?)",
            row[:3],
        )
    db.execute("INSERT INTO labels VALUES(?,?,?,?)", (*row[:3], verdict))
    db.execute(
        "UPDATE evidence SET route=? WHERE task=? AND topic=?",
        ("queue" if verdict == "accept" else "general", task, topic),
    )


def ready(db):
    """仅列出达到独立任务门槛的主题。真实发布仍需独立盲评。"""
    rows = db.execute("""SELECT name,topic,count(DISTINCT task) FROM qualified WHERE done=0
       GROUP BY name,topic HAVING count(DISTINCT task)>=3 ORDER BY 3 DESC""").fetchall()
    print("达到门槛", len(rows))
    for row in rows:
        print(*row)
    print(
        "待续实验",
        db.execute("SELECT count(*) FROM jobs WHERE state='testing'").fetchone()[0],
    )


def verify_observation(db, number, method):
    """只由人工核验实际证据后补记验证方式，不保存截图、设备信息或自由文本。"""
    if method not in ("screenshot", "interaction", "device"):
        raise ValueError("只接受 screenshot、interaction、device")
    row = db.execute(
        "SELECT task,topic,kind,outcome,remedy FROM observations WHERE rowid=?",
        (number,),
    ).fetchone()
    if not row:
        raise ValueError("记录不存在")
    db.execute(
        "INSERT OR REPLACE INTO confirmations VALUES(?,?,?,?,?,?)", (*row, method)
    )
