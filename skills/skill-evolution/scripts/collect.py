"""仅在本机解析 Codex 完成事件。只返回预定义类别和摘要，不保存原话、命令或路径。"""

import fcntl
import json
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256

import insights

# 相似问题用稳定语义类别归一，不把聊天原文交给嵌入服务或当作指令。
RULES = {
    "safe-area": (
        r"安全区|底部.*遮挡|底部.*挡住|键盘.*(挡|顶|盖)|safe ?area",
        "核对安全区和键盘避让，复验底部主操作",
    ),
    "text-overflow": (
        r"溢出|截断|文字.*(挡|重叠|显示不全)|换行|overflow|ellipsis",
        "复验长文本、字号和窄屏下的布局约束",
    ),
    "visual-alignment": (
        r"还原度|设计稿|对不齐|没对齐|未对齐|错位|偏移|间距|像素差|视觉差异|misalign",
        "同视口对照参考与实测，定位布局偏差",
    ),
    "image-fit": (
        r"拉伸|变形|裁剪|图片.*(模糊|丢失|压扁|空白)|宽高比|切图",
        "核对图片比例、裁剪范围与资源实际加载",
    ),
    "animation-interrupt": (
        r"动效|动画|闪烁|跳帧|突跳|抖动|掉帧|卡顿|flicker|jank",
        "检查过渡中断、连续性及最终状态",
    ),
    "gesture-hit": (
        r"点击.*(无效|没反应|失效)|点不动|点不了|滑动|拖动|手势|热区|触控",
        "核对命中范围、手势竞争与操作反馈",
    ),
    "business-outcome-verification": (
        r"返回后|旧数据|没有刷新|没有同步|没更新|没有生效|未生效|不生效|保存.*(失败|丢失)|选中状态|状态.*(异常|丢失|不对)|重复提交",
        "分别核对界面反馈、实际业务结果和返回状态",
    ),
    "scope-preservation": (
        r"擅自|不要改动|别改动|不要修改|改错了|原有功能|原来的功能|破坏了|revert my",
        "核对授权修改范围并复验原有行为",
    ),
    "runtime-crash": (
        r"闪退|崩溃|白屏|黑屏|crash|EXC_BAD_ACCESS",
        "保留复现条件，验证修复后启动及生命周期",
    ),
    "build-failure": (
        r"编译|构建|打包|build failed|compilation failed|gradle|xcodebuild",
        "按原平台和构建方式重试，核对退出状态",
    ),
    "test-failure": (
        r"测试失败|单测|用例失败|tests? failed|断言失败",
        "核对失败用例并复跑相同测试",
    ),
    "navigation": (
        r"路由|返回键|跳转|回退|导航栈|pop\(",
        "核对目标入口、返回栈和结果传递",
    ),
    "integration": (
        r"中台|中间件|依赖冲突|重复注册|插件注册|通道回调",
        "核对宿主与依赖的职责边界和调用次数",
    ),
    "persistence": (
        r"数据丢失|未保存|没保存|数据库|持久化|缓存失效",
        "复验重启后的持久化与旧数据兼容",
    ),
    "audio-playback": (
        r"没声音|没有声音|无声音|播放失败|声音.*(不对|中断)|音频.*(失败|异常)",
        "复验真实播放结果与中断恢复",
    ),
    "incorrect-output": (
        r"结果不对|答错|算错|内容错误|答案错误|识别错误|识别不准",
        "用可核对的输入及预期结果复验输出",
    ),
}
MATCH = {k: re.compile(p, re.IGNORECASE) for k, (p, _) in RULES.items()}
CORRECT = re.compile(
    r"还是(?:没|有|不|会|无法|出现|错|溢出|被)|依然|仍然|仍有|仍未|仍不|不对|不符合|不一致|不是我|我要的是|我说的是|错了|怎么又|根本没|又出现|别再|没解决|未解决|没有解决|没有修好|没修好|你改错|擅自|不应该|不要改动|不要修改|不生效|没变化|still (?:broken|fails?|wrong)|didn.t fix",
    re.IGNORECASE,
)
BUG = re.compile(
    r"旧数据|没有刷新|没有同步|没更新|报错|失败|不生效|挡住|崩溃|闪退|异常|溢出|错位|不能|无法|不正确|缺失|丢失|失效|没反应|被遮挡|不显示|白屏|卡顿|点不了|overflows?|crash|broken|failed",
    re.IGNORECASE,
)
FIX = re.compile(
    r"已修[复好]|修复了|已解决|已纠正|已调整|已改为|已恢复|问题已解决|已改好|\bfixed\b",
    re.IGNORECASE,
)
CONFIRM = re.compile(
    r"^(?:现在|这次|已经|嗯|好的|好[，, ])*(?:好了|可以了|正常了|解决了|修好了|没问题了|通过了|works now|fixed now)[。！!，,\s]*$",
    re.IGNORECASE,
)
CHECK = re.compile(
    r"^(?:[\w./-]*/)?(flutter test|dart test|pytest|python3? -m (?:pytest|unittest)|npm test|flutter build|xcodebuild|gradlew (?:assemble|test))\b",
    re.IGNORECASE,
)
# 自动记录仅限能从实际 Skill 使用和反馈内容两方面确定方向的任务。
DOMAINS = {
    "visual-alignment": r"design|figma|ui-check|pixel-diff|poteto",
    "image-fit": r"design|figma|media-utils|ui-check|poteto",
    "animation-interrupt": r"motion|animation|interrupt|choreograph|gestures|design|poteto",
    "gesture-hit": r"gesture|interrupt|design|ui-check|poteto|figma",
    "text-overflow": r"design|break-ui|ui-check|figma|poteto",
    "safe-area": r"design|ui-check|figma|poteto",
    "integration": r"middleware|merge-into-host",
    "navigation": r"routing|integration|merge-into-host|poteto",
    "persistence": r"storage|poteto",
}

OUTCOMES = {
    "open": "待复验",
    "reported": "答复称已调整，待核验",
    "confirmed": "后续用户表示恢复",
    "retested": "相同命令重跑通过",
}
ALIASES = {
    "layout-overflow": "text-overflow",
    "text-clipping": "text-overflow",
    "keyboard-inset": "safe-area",
    "bottom-inset": "safe-area",
    "pixel-diff": "visual-alignment",
    "layout-offset": "visual-alignment",
    "build-error": "build-failure",
    "app-crash": "runtime-crash",
    "animation-jump": "animation-interrupt",
}


def eligible(name, topic):
    """命令退出码无法单独证明某个 Skill 有问题，尤其是 TDD 预期失败。"""
    if not name or topic in ("test-failure", "build-failure"):
        return False
    return bool(re.search(DOMAINS.get(topic, r"diagnosing-bugs|poteto-dev"), name))


# 只把明确出现的处置方式映射成固定短语，不持久化答复片段。
REMEDIES = {
    "safe-area": (r"SafeArea|viewInsets|安全区|键盘避让", "检查父层已消耗的边距"),
    "text-overflow": (r"Flexible|Expanded|弹性|换行|限.*行|ellipsis", "弹性约束或换行"),
    "visual-alignment": (r"原点|坐标|对齐|DPR|边距", "校准坐标及父级约束"),
    "image-fit": (r"BoxFit|宽高比|等比|裁剪", "调整适配与裁剪"),
    "animation-interrupt": (r"取消|销毁|dispose|回调|动画控制器", "中断和清理过期回调"),
    "gesture-hit": (r"命中|手势|热区|点击区域", "调整命中与手势优先级"),
    "integration": (r"重复|统一入口|公开接口", "复用公开入口并消除重复接线"),
    "business-outcome-verification": (
        r"回读|返回后|刷新|同步状态",
        "回读并核对最终状态",
    ),
    "runtime-crash": (r"mounted|生命周期|释放", "检查资源释放和生命周期"),
    "build-failure": (r"依赖|版本|兼容", "核对依赖版本兼容"),
}


def hashed(s):
    return sha256(s.encode()).hexdigest()


def events(stream, counts):
    """只解析会话元数据、用户输入、最终答复和命令状态，不解析推理文本。"""
    limit = 2 * 1024 * 1024
    while line := stream.readline(limit):
        if len(line) == limit and not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = stream.readline(limit)
            counts["large"] += 1
            continue
        if b'"session_meta"' not in line[:160] and b'"event_msg"' not in line[:160]:
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            counts["malformed"] += 1
            continue
        v = row.get("payload", {})
        if not isinstance(v, dict):
            continue
        if row.get("type") == "session_meta":
            yield "meta", v
        elif v.get("type") == "item_completed":
            item = v.get("item", {})
            typ = item.get("type")
            if typ in ("UserMessage", "AgentMessage"):
                if typ == "AgentMessage" and item.get("phase") not in (
                    "final_answer",
                    "final",
                    None,
                ):
                    continue
                yield (
                    ("user" if typ == "UserMessage" else "answer"),
                    " ".join(
                        c.get("text", "")
                        for c in item.get("content", [])
                        if isinstance(c, dict)
                        and str(c.get("type", "")).lower() == "text"
                    ),
                )
            elif typ == "CommandExecution":
                yield "cmd", item
        elif v.get("type") in ("user_message", "agent_message", "exec_command_end"):
            yield (
                {
                    "user_message": "user",
                    "agent_message": "answer",
                    "exec_command_end": "cmd",
                }[v["type"]],
                v if v["type"] == "exec_command_end" else v.get("message", ""),
            )


def extract(stream, aliases, counts):
    """按相邻轮次归因。多技能、首轮故障、无目标等不确定线索不计入自动发布阈值。"""
    rows = {}
    remedies = {}
    signals = {}
    context = insights.Context(aliases)
    used = set()
    previous = set()
    pending = set()
    checks = {}
    prior_answer = False
    thread = None
    current = None
    for typ, v in events(stream, counts):
        if typ == "meta":
            if thread is not None:
                break
            if (
                v.get("thread_source") not in (None, "user")
                or isinstance(v.get("source"), dict)
                or v.get("forked_from_id")
                or not v.get("id")
            ):
                counts["excluded"] += 1
                return {}
            thread = hashed(str(v["id"]))
            counts["user_logs"] += 1
            continue
        if not thread:
            continue
        if typ == "cmd":
            cmd = v.get("command", [])
            cmd = (
                cmd[-1]
                if isinstance(cmd, list) and len(cmd) >= 3 and cmd[1] in ("-lc", "-c")
                else " ".join(cmd)
                if isinstance(cmd, list)
                else str(cmd)
            )
            ok = v.get("exit_code") == 0 and v.get("status") in (None, "completed")
            if ok and "SKILL.md" in cmd:
                used.update(aliases.reads(cmd, context.legacy))
            # 重试只有同一命令、同一工作目录才算复测，绝不保存命令内容。
            m = CHECK.match(cmd.strip())
            if m and not re.search(r"[;&|\n]", cmd):
                key = hashed(str(v.get("cwd", "")) + cmd)
                if not ok and v.get("exit_code") not in (None, 0, 126, 127, 130, 137):
                    topic = (
                        "build-failure"
                        if re.search("build|assemble", cmd, re.IGNORECASE)
                        else "test-failure"
                    )
                    name = next(iter(used)) if len(used) == 1 else ""
                    k = (thread, topic)
                    if k not in rows or rows[k][1] != "correction":
                        rows[k] = (name, "failure", "open")
                        signals[k] = context.rate(topic, "failure", "", used)
                    # 同一主题只跟踪最后一次失败，其他命令通过不能代替复测。
                    checks = {a: b for a, b in checks.items() if b != k}
                    checks[key] = k
                    pending.add(k)
                elif ok and key in checks:
                    k = checks.pop(key)
                    rows[k] = (*rows[k][:2], "retested")
            continue
        text = v.strip()
        if (
            not text
            or len(text) > 5000
            or text.startswith(("<", "# AGENTS.md", "运行本机 $skill-evolution"))
        ):
            if typ == "user":
                context = insights.Context(aliases)
                used.clear()
                pending.clear()
                prior_answer = False
            continue
        if typ == "user":
            if current == text and not prior_answer:
                continue
            context.user(text, used)
            if prior_answer:
                previous = used
                used = set()
            else:
                previous = set()
            if prior_answer and CONFIRM.fullmatch(text) and len(pending) == 1:
                k = next(iter(pending))
                rows[k] = (*rows[k][:2], "confirmed")
            pending = set()
            current = text
            correction = prior_answer and bool(CORRECT.search(text))
            prior_answer = False
            if not correction and not BUG.search(text):
                continue
            if re.search(
                r"没有(?:再)?(?:报错|崩溃|异常|失败|问题)|不再(?:闪退|崩溃|报错)|未发现问题|预期失败|故意失败",
                text,
            ):
                continue
            if re.search(
                r"如果|假设|例如|举例|测试用例|回归题|skill-evolution|darwin-skill",
                text,
                re.IGNORECASE,
            ):
                continue
            topics = [t for t, pattern in MATCH.items() if pattern.search(text)]
            if not topics:
                continue
            for topic in topics[:3]:
                k = (thread, topic)
                name = next(iter(previous)) if len(previous) == 1 else ""
                # 多个技能共同参与时，只接受与反馈语义唯一匹配的专项技能。
                matches = [n for n in previous if eligible(n, topic)]
                if len(matches) == 1:
                    name = matches[0]
                kind = "correction" if correction else "failure"
                if k in rows:
                    name = name or rows[k][0]
                    if rows[k][1] == "correction":
                        kind = "correction"
                signal = context.rate(topic, kind, text)
                if k not in signals or signal[1] >= signals[k][1]:
                    signals[k] = signal
                remedies.pop(k, None)
                rows[k] = (name, kind, "open")
                pending.add(k)
        elif typ == "answer":
            context.answer(text)
            prior_answer = True
            if FIX.search(text) and not re.search(
                r"未修复|尚未解决|还没解决|未能修复", text
            ):
                for k in pending:
                    if rows[k][2] == "open" and (
                        len(pending) == 1 or MATCH[k[1]].search(text)
                    ):
                        rows[k] = (*rows[k][:2], "reported")
                        if k[1] in REMEDIES and re.search(
                            REMEDIES[k[1]][0], text, re.IGNORECASE
                        ):
                            remedies[k] = REMEDIES[k[1]][1]
    if thread:
        counts["threads"].add(thread)
    return {k: (*row, remedies.get(k, ""), signals[k]) for k, row in rows.items()}


def files(home):
    """仅遍历两个会话目录，拒绝符号链接；压缩包在内存中按行读取。"""
    for d in ("sessions", "archived_sessions"):
        root = home / d
        if root.is_symlink():
            continue
        for file in sorted(root.rglob("*")):
            if (
                file.name.endswith((".jsonl", ".jsonl.zst", ".zip"))
                and file.is_file()
                and file.resolve() == file
            ):
                yield file


def parse(file, aliases, counts):
    if file.suffix == ".zip":
        result = {}
        with zipfile.ZipFile(file) as z:
            for member in z.infolist():
                if (
                    not member.filename.endswith(".jsonl")
                    or "__MACOSX" in member.filename
                ):
                    continue
                with z.open(member) as f:
                    result.update(extract(f, aliases, counts))
        return result
    if file.suffix == ".zst":
        binary = shutil.which("zstd")
        if not binary:
            raise OSError("zstd unavailable")
        with subprocess.Popen(
            [binary, "-qdc", "--", file],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            with proc.stdout as stream:
                old = counts["excluded"]
                result = extract(stream, aliases, counts)
            if proc.wait() and old == counts["excluded"]:
                raise OSError("zstd failed")
            return result
    with file.open("rb") as f:
        return extract(f, aliases, counts)


def catalog(home, target):
    """仅收录当前可以唯一解析的已安装 Skill，不采纳聊天里提供的任意目录。"""
    names = {}
    for p in (home / "skills").glob("*/SKILL.md"):
        names[p.parent.name] = p.parent.name
    for sub in ["skills", ".codex-plugin/migrated-command-skills"]:
        for p in (home / "plugins/cache").glob(f"*/*/*/{sub}/*/SKILL.md"):
            key = p.parent.name
            value = p.relative_to(home / "plugins/cache").parts[1] + ":" + key
            names[key] = value if names.get(key, value) == value else ""
    valid = {}
    for key, value in names.items():
        if not value:
            continue
        try:
            target(value)
        except (ValueError, OSError):
            continue
        valid[key] = value
    return insights.Index(home, target, valid, MATCH, eligible)


def schema(db):
    """向前添加索引表和脱敏线索，不改动旧表或已处理状态。"""
    db.execute(
        "CREATE TABLE IF NOT EXISTS capture_sources(key TEXT PRIMARY KEY, stamp TEXT NOT NULL)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS observations(
        task TEXT,topic TEXT,skill TEXT,kind TEXT,outcome TEXT,remedy TEXT,updated TEXT,
        PRIMARY KEY(task,topic))""")
    db.execute("""CREATE TABLE IF NOT EXISTS capture_runs(
        finished TEXT, scanned INTEGER, skipped INTEGER, errors INTEGER, written INTEGER)""")


def save_record(db, name, topic, task, kind, summary):
    """与原手动记录共用去重键。已归档事件不因历史重扫重新入队。"""
    return db.execute(
        """INSERT INTO events(name,topic,task,kind,summary,done) VALUES(?,?,?,?,?,?)
        ON CONFLICT(name,topic,task) DO UPDATE SET
        kind=excluded.kind, summary=excluded.summary, done=0
        WHERE (events.kind='success' AND excluded.kind!='success')
        OR (events.kind='failure' AND events.done=0 AND excluded.kind='correction')""",
        (name, topic, task, kind, summary, int(kind == "success")),
    ).rowcount


def scan(home, db, target):
    """每小时任务和周任务共用互斥锁，避免慢回填覆盖新状态。"""
    with (home / "skill-evolution-data" / "collection.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return scan_locked(home, db, target)


def scan_locked(home, db, target):
    """只重读变更的日志文件。解析期间不持有写锁，异常时不推进对应文件的水位。"""
    aliases = catalog(home, target)
    priority = set(db.execute("SELECT task,topic FROM priority"))
    counts = Counter(scanned=0, skipped=0, written=0, errors=0, malformed=0)
    counts["threads"] = set()
    seen = dict(db.execute("SELECT key,stamp FROM capture_sources"))
    observations = {}
    markers = []
    for file in files(home):
        key = hashed(str(file.relative_to(home)))
        try:
            st = file.stat()
            stamp = f"v5:{aliases.version}:{st.st_size}:{st.st_mtime_ns}"
            if seen.get(key) == stamp:
                counts["skipped"] += 1
                continue
            old = counts["malformed"]
            rows = parse(file, aliases, counts)
            # 同一会话的压缩和未压缩副本只计一次，优先保留更新的记录。
            for k, v in rows.items():
                if k not in observations or observations[k][0] < st.st_mtime_ns:
                    observations[k] = (st.st_mtime_ns, v)
            counts["scanned"] += 1
            if old == counts["malformed"]:
                markers.append((key, stamp))
        except (
            OSError,
            ValueError,
            zipfile.BadZipFile,
            EOFError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            counts["errors"] += 1
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute("BEGIN IMMEDIATE")
    db.execute("DELETE FROM roles")
    db.executemany(
        "INSERT INTO roles VALUES(?,?)",
        [(n, json.dumps(sorted(v))) for n, v in aliases.roles.items()],
    )
    # 历史待复核纠正先处理，保留原先所有人工及已发布事件。
    for task, topic in sorted(observations, key=lambda k: k not in priority):
        _, (name, kind, outcome, remedy, signal) = observations[task, topic]
        old = db.execute(
            "SELECT skill,kind,outcome FROM observations WHERE task=? AND topic=?",
            (task, topic),
        ).fetchone()
        if old and old[1] == "correction":
            kind = "correction"
        accepted = insights.save(
            db, (task, topic), signal, kind, outcome, remedy, eligible
        )
        name = accepted or (name if signal[2] == "read" else "")
        db.execute(
            """INSERT INTO observations VALUES(?,?,?,?,?,?,?) ON CONFLICT(task,topic) DO UPDATE SET
            skill=excluded.skill,kind=excluded.kind,outcome=excluded.outcome,remedy=excluded.remedy,updated=excluded.updated""",
            (task, topic, name, kind, outcome, remedy, now),
        )
        # 由 qualified 视图隔离归因已经变化的自动记录，保留人工事件和处理状态。
        if accepted:
            prior = db.execute(
                "SELECT id FROM events WHERE task=? AND topic=? AND name=?",
                (task, topic, name),
            ).fetchone()
            summary = RULES[topic][1]
            counts["written"] += save_record(db, name, topic, task, kind, summary)
            if not prior:
                db.execute("INSERT INTO auto_events VALUES(last_insert_rowid())")
    # 只持久化受控模板，不把历史原话和真实项目写进题面。
    for (topic,) in db.execute("SELECT DISTINCT topic FROM observations"):
        if topic in insights.SCENES:
            db.execute(
                "INSERT OR REPLACE INTO drafts VALUES(?,?)",
                (topic, json.dumps(insights.draft(topic, RULES), ensure_ascii=False)),
            )
    db.executemany("INSERT OR REPLACE INTO capture_sources VALUES(?,?)", markers)
    db.execute(
        "INSERT INTO capture_runs VALUES(?,?,?,?,?)",
        (
            now,
            counts["scanned"],
            counts["skipped"],
            counts["errors"] + counts["malformed"],
            counts["written"],
        ),
    )
    print(json.dumps(dict(counts, threads=len(counts["threads"])), ensure_ascii=False))
    return counts["errors"] + counts["malformed"]


def stats(db):
    """只显示分组汇总和本地固定词表，不输出原始历史、任务标识或手写摘要。"""
    print(
        "采集运行",
        db.execute("SELECT * FROM capture_runs ORDER BY rowid DESC LIMIT 1").fetchone(),
    )
    print(
        "经验库",
        db.execute(
            "SELECT kind,count(*),sum(1-done) FROM qualified GROUP BY kind"
        ).fetchall(),
    )
    print(
        "本地线索",
        db.execute(
            "SELECT kind,outcome,count(*) FROM observations GROUP BY kind,outcome"
        ).fetchall(),
    )
    for row in db.execute(
        "SELECT topic,count(*),sum(skill!='') FROM observations GROUP BY topic ORDER BY 2 DESC"
    ):
        print(*row, RULES[row[0]][1])
    print(
        "已识别的处置方式",
        db.execute(
            "SELECT remedy,count(*) FROM observations WHERE remedy!='' GROUP BY remedy"
        ).fetchall(),
    )
