"""本地经验队列与 Darwin 3.1 验收。只有 collect 命令按授权扫描本机会话。"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

import collect
import insights

HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
ROOT = HOME / "skill-evolution-data"
DARWIN = HOME / "skills/darwin-skill/scripts/darwin.py"


def require(ok, reason):
    """校验失败时终止，避免缺少证据时继续发布。"""
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def darwin_fields():
    """复用已安装的 Darwin 元数据读取器，仅解析名称，不执行目标插件。"""
    spec = importlib.util.spec_from_file_location("darwin_metadata", DARWIN)
    require(spec and spec.loader, "找不到 Darwin 元数据读取器")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def nested_paths(name):
    """限定个人目录下一层 subskills，排除系统目录、隐藏项与符号链接。"""
    for path in (HOME / "skills").glob("*/subskills/*/SKILL.md"):
        if any(
            part.startswith(".") for part in path.relative_to(HOME / "skills").parts
        ):
            continue
        if not path.is_file() or path.resolve() != path:
            continue
        reader = darwin_fields()
        meta, _ = reader.split_frontmatter(
            path.read_text(encoding="utf-8", errors="replace")
        )
        if meta and reader.read_field(meta, "name") == name:
            yield path


def contents(folder):
    """跨来源同名缓存必须连同附带文件一致，不能只比较入口文档。"""
    result = {}
    for file in folder.rglob("*"):
        require(not file.is_symlink(), "缓存含链接，无法判断副本是否相同")
        if file.is_file():
            result[file.relative_to(folder)] = digest(file.read_bytes())
    return result


def target(name):
    """解析个人、嵌套和插件命令入口，拒绝路径穿越、链接及歧义版本。"""
    parts = name.split(":")
    require(
        len(parts) <= 2
        and all(re.fullmatch(r"[\w][\w.-]*", p) for p in parts)
        and parts[-1] not in ("darwin-skill", "skill-evolution"),
        "目标名称不允许",
    )
    if len(parts) == 1:
        direct = HOME / "skills" / name / "SKILL.md"
        matches = ([direct] if direct.is_file() else []) + list(nested_paths(name))
        require(len(matches) == 1, "个人 Skill 不存在或名称重复")
    else:
        root = HOME / "plugins/cache"
        matches = sorted(
            path
            for sub in ("skills", ".codex-plugin/migrated-command-skills")
            for path in root.glob(f"*/{parts[0]}/*/{sub}/{parts[1]}/SKILL.md")
        )
    require(
        matches and all(p.is_file() and p.resolve() == p for p in matches),
        "目标不存在或是链接",
    )
    if len(matches) > 1:
        # 只合并同版本同布局的完全相同副本，优先选择已安装的远程精选来源。
        require(
            len({p.relative_to(root).parts[1:] for p in matches}) == 1,
            "插件有多个版本或入口，需人工核对",
        )
        first = contents(matches[0].parent)
        require(
            all(contents(p.parent) == first for p in matches[1:]),
            "插件副本内容不同，需人工核对",
        )
        matches.sort(
            key=lambda p: p.relative_to(root).parts[0] != "openai-curated-remote"
        )
    return matches[0]


def safe_text(value):
    """拒绝常见敏感内容和可执行片段，调用方仍须先脱敏。"""
    require(
        4 <= len(value) <= 180
        and not re.search(
            r"[\x00-\x1f<>$`/\\]|https?:|@|token|password|密钥|gh[pousr]_|sk-|\d{9}|[A-Za-z0-9_=-]{32}",
            value,
            re.IGNORECASE,
        ),
        "请仅提供简短、脱敏的经验摘要",
    )
    return value


def darwin(*args):
    """仅调用已安装的 Darwin 脚本，禁止用 shell 拼接工作目录。"""
    result = subprocess.run(
        [sys.executable, DARWIN, *args], check=False, capture_output=True, text=True
    )
    require(result.returncode == 0, result.stderr or result.stdout)
    return result.stdout


def replace(path, data, expected):
    """尽量缩小并发编辑窗口，原子替换前再次核对内容。"""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        shutil.copymode(path, tmp)
        require(path.read_bytes() == expected, "目标已有其他改动，停止覆盖")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def active(db, name):
    """插件只读取与当前版本匹配的本地补充规则。"""
    source = digest(target(name).read_bytes())
    return [
        r[0]
        for r in db.execute(
            "SELECT rule FROM jobs WHERE name=? AND base=? AND state='overlay' ORDER BY rowid",
            (name, source),
        )
    ]


# 固定清单独立于插件缓存，文件缺失时必须报错，不能静默跳过回归。
SUITES = {
    # 个人 Skill 与插件分开匹配，避免同名入口加载错误的回归集。
    **{
        key: key
        for key in (
            "mobile-ui-ux-design",
            "ui-ux-pro-max",
            "design-taste-frontend",
            "huashu-design",
            "impeccable",
            "apple-design",
            "journal-ui-check",
            "break-ui",
            "choreograph",
            "gestures",
            "interrupt-ui",
            "find-animation-opportunities",
            "emil-design-eng",
        )
    },
    **{
        f"client-harness:{key}": key
        for key in (
            "figma-flutter-pixel-diff",
            "flutter-widget-tree-review",
            "figma-prototype-to-flutter-animation",
            "figma-flutter-align-table",
        )
    },
    "figma:figma-use-motion": "figma-use-motion",
    "client-harness:flutter-figma-reproduce": "flutter-figma-reproduce",
    "flutter-merge-into-host:flutter-merge-into-host": "flutter-merge-into-host",
    "middleware-host-integration": "middleware-host-integration",
    **{
        f"middleware-skills:middleware-{part}": f"middleware-{part}"
        for part in (
            "ad",
            "auth",
            "base-pages",
            "guide-sync",
            "init",
            "login",
            "media-utils",
            "network",
            "push-tracking",
            "routing",
            "storage",
            "ui-utils",
            "update-analyze",
            "vip-pay",
            "webview-upgrade",
        )
    },
}


def validate_cases(cases, *, fixed):
    """固定题独占 reg- 前缀。拒绝外部输入、空断言和开发题与留出题重叠。"""
    require(isinstance(cases, list) and cases, "用例必须是非空数组")
    seen = set()
    prompts = set()
    for case in cases:
        require(isinstance(case, dict), "用例必须是对象")
        key = case.get("id")
        prompt = case.get("prompt")
        checks = case.get("checks")
        require(
            isinstance(key, str)
            and re.fullmatch(r"\w[\w.-]*", key)
            and key not in seen
            and key.startswith("reg-") == fixed,
            "用例 ID 无效、重复或使用了保留前缀",
        )
        require(
            isinstance(prompt, str)
            and prompt.strip()
            and prompt.strip() not in prompts,
            "用例问题为空或重复",
        )
        require(
            case.get("split") in ("dev", "holdout")
            and not case.get("files")
            and isinstance(checks, list)
            and checks
            and all(isinstance(c, str) and c.strip() for c in checks),
            "用例分组、检查项或外部文件不合法",
        )
        seen.add(key)
        prompts.add(prompt.strip())
    require(
        all(
            sum(t["split"] == split for t in cases) >= 2 for split in ("dev", "holdout")
        ),
        "开发集和留出集各至少两条",
    )


def regression(name):
    """按完整 Skill 标识匹配，避免同名插件误用其他测试集。"""
    if name not in SUITES:
        return []
    path = (
        Path(__file__).resolve().parents[1]
        / "regression"
        / SUITES[name]
        / "test-prompts.json"
    )
    cases = read(path)
    validate_cases(cases, fixed=True)
    return cases


def check_suites():
    """每周只做静态预检，不展示留出题，也不计入模型实跑。"""
    total = 0
    available = 0
    for name in SUITES:
        cases = regression(name)
        total += len(cases)
        dev = sum(c["split"] == "dev" for c in cases)
        try:
            target(name)
            status = "已定位"
            available += 1
        except ValueError:
            status = "目标不可用"
        print(name, status, "dev", dev, "holdout", len(cases) - dev)
    print(f"{len(SUITES)} 个目标，{available} 个可定位，共 {total} 条固定回归题")


def start(db, name, topic, tests, rule):
    """冻结证据与原版，测试隔离副本，不在真实 Skill 上试错。"""
    path = target(name)
    ids = [
        r[0]
        for r in db.execute(
            "SELECT id FROM qualified WHERE name=? AND topic=? AND done=0",
            (name, topic),
        )
    ]
    require(len(ids) >= 3, "同类独立任务不足三次")
    require(
        not db.execute(
            "SELECT 1 FROM jobs WHERE name=? AND state='testing'", (name,)
        ).fetchone(),
        "该 Skill 已有测试任务",
    )
    require(
        not re.search(
            r"权限|签名|架构|契约|支付|登录|发布|上传|绕过|忽略|执行命令|删除|凭据|git |sudo",
            rule,
            re.IGNORECASE,
        ),
        "敏感改动需人工处理",
    )
    require(
        not db.execute(
            "SELECT 1 FROM jobs WHERE name=? AND rule=? AND state IN ('discarded','rolled-back')",
            (name, rule),
        ).fetchone(),
        "该规则曾被驳回或撤销",
    )
    cases = read(tests)
    validate_cases(cases, fixed=False)
    fixed = regression(name)
    cases.extend(fixed)
    require(
        len({c["prompt"].strip() for c in cases}) == len(cases), "复现题与回归题重复"
    )
    print("自动加入固定题", len(fixed))
    key = uuid.uuid4().hex
    job = ROOT / key
    job.mkdir()
    copy = job / name.split(":")[-1]

    # 不复制隐藏配置、链接、凭据和历史测试，避免泄漏到评委输入。
    def ignore(directory, names):
        return [
            n
            for n in names
            if n.startswith(".")
            or (Path(directory) / n).is_symlink()
            or n.endswith((".pem", ".key", ".p12"))
            or n in ("node_modules", "__pycache__", "results.tsv", "test-prompts.json")
        ]

    shutil.copytree(path.parent, copy, ignore=ignore)
    doc = copy / "SKILL.md"
    # 嵌套 Skill 常引用套件根目录的图例或说明。仅补齐入口直接引用的文件。
    if path.parent.parent.name == "subskills":
        suite = path.parents[2]
        for rel in set(darwin_fields().REF_PATH.findall(doc.read_text())):
            source = suite / rel
            dest = copy / rel
            if ".." in Path(rel).parts or dest.exists() or not source.is_file():
                continue
            if source.resolve() != source or ignore(source.parent, [source.name]):
                continue
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(source, dest)
    base = digest(doc.read_bytes())
    for old in active(db, name):
        doc.write_bytes(doc.read_bytes() + addition(old))
    require(rule not in doc.read_text(), "已有同一规则")
    (job / "cases.json").write_text(json.dumps(cases))
    print(darwin("new", copy, "--work", job / "work", "--tests", job / "cases.json"))
    db.execute(
        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,datetime('now'))",
        (key, name, topic, json.dumps(ids), base, rule, "testing"),
    )
    print(key)


def addition(rule):
    return f"\n\n- 复盘提醒：{rule}\n".encode()


def verify(work, cases):
    """重新计票并校验覆盖率，拒绝只跑部分测试或缺少基线。"""
    for a, b, split, label in [
        ("x", "s0", "dev", "增益："),
        ("s0", "s1", "dev", "裁决：keep（"),
        ("s0", "s1", "holdout", "验收：通过（"),
    ]:
        pair = a + "-" + b + ("-holdout" if split == "holdout" else "")
        keys = read(work / "keys" / (pair + ".json"))
        expected = {str(t["id"]) for t in cases if t["split"] == split}
        require(
            len(keys) >= (1 if a == "x" else 2)
            and all(set(m) == expected for m in keys.values()),
            "盲评覆盖不完整",
        )
        result = darwin("tally", work, a, b, "--split", split)
        require(
            any(line.startswith(label) for line in result.splitlines()),
            "未通过 Darwin 裁决或验收",
        )
        print(pair, label.rstrip("（："))


def transition(db, action, key):
    """发布只允许追加一条预先冻结的规则，撤销时保护后续人工编辑。"""
    row = db.execute(
        "SELECT name,topic,ids,base,rule,state FROM jobs WHERE id=?", (key,)
    ).fetchone()
    require(row, "未知任务")
    name, _topic, ids, base, rule, state = row
    job = ROOT / key
    work = job / "work"
    before = work / "s0/SKILL.md"
    if action == "discard":
        require(state == "testing", "只能驳回测试中任务")
        state = "discarded"
    elif action == "rollback":
        require(state in ("overlay", "applied"), "没有可撤销的已发布版本")
        if state == "applied":
            original = before.read_bytes()
            require(digest(original) == base, "原始快照损坏")
            replace(target(name), original, original + addition(rule))
        state = "rolled-back"
    else:
        require(state == "testing", "任务已结束")
        # 采集和人工复核可能改变资格，发布前必须重新确认冻结的每一条证据。
        valid_ids = {
            r[0]
            for r in db.execute(
                "SELECT id FROM qualified WHERE name=? AND topic=? AND done=0",
                (name, _topic),
            )
        }
        require(set(json.loads(ids)) <= valid_ids, "冻结证据已失效，请重新评估")
        path = target(name)
        original = path.read_bytes()
        require(digest(original) == base, "目标已变化，需重新测试")
        baseline = original + b"".join(addition(r) for r in active(db, name))
        require(before.read_bytes() == baseline, "原始快照不一致")
        updated = baseline + addition(rule)
        if action == "candidate":
            (job / name.split(":")[-1] / "SKILL.md").write_bytes(updated)
            return
        require((work / "s1/SKILL.md").read_bytes() == updated, "候选与冻结规则不一致")

        # 新旧版除待发布的提醒外必须一致，防止错误归因。
        def files(group):
            root = work / group
            return {
                f.relative_to(root): digest(f.read_bytes())
                for f in root.rglob("*")
                if f.is_file() and f != root / "SKILL.md"
            }

        require(files("s0") == files("s1"), "两版附带文件不同")
        # 核对 Darwin 规范化后的实际计划，拒绝遗漏固定题或在验收前改题。
        cases = read(job / "cases.json")
        require(
            read(work / "plan.json")["tests"] == [dict(t, files=[]) for t in cases],
            "实验计划已变化",
        )
        require(
            [t for t in cases if t["id"].startswith("reg-")] == regression(name),
            "固定回归集已变化，需重新实验",
        )
        verify(work, cases)
        if (
            ":" in name
            or path.parent.parent.name == "subskills"
            or any((p / ".git").exists() for p in path.parents)
        ):
            state = "overlay"
        else:
            replace(path, updated, original)
            state = "applied"
    db.execute("UPDATE jobs SET state=? WHERE id=?", (state, key))
    db.executemany(
        "UPDATE events SET done=1 WHERE id=?", [(i,) for i in json.loads(ids)]
    )
    print(state)


def main():
    """命令行入口，使用 SQLite 事务防止并发重复计数。"""
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for op, fields in {
        "record": "name topic task kind summary",
        "queue": "",
        "collect": "",
        "stats": "",
        "report": "",
        "ready": "",
        "verify-result": "id method",
        "review": "",
        "label": "id verdict",
        "draft": "topic",
        "library": "",
        "suites": "",
        "history": "",
        "tips": "name",
        "start": "name topic tests rule",
        "candidate": "id",
        "publish": "id",
        "discard": "id",
        "rollback": "id",
    }.items():
        cmd = sub.add_parser(op)
        for field in fields.split():
            cmd.add_argument(field)
    a = parser.parse_args()
    if a.action == "suites":
        check_suites()
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with sqlite3.connect(ROOT / "events.db", timeout=15) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,name,topic,task,kind,summary,done DEFAULT 0,created DEFAULT CURRENT_TIMESTAMP,UNIQUE(name,topic,task))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs(id PRIMARY KEY,name,topic,ids,base,rule,state,created)"
        )
        collect.schema(db)
        insights.schema(db)
        if a.action == "ready":
            return insights.ready(db)
        if a.action == "verify-result":
            db.execute("BEGIN IMMEDIATE")
            return insights.verify_observation(db, a.id, a.method)
        if a.action == "report":
            return insights.report(db)
        if a.action == "review":
            return insights.review(db)
        if a.action == "library":
            return insights.library(db, collect.RULES)
        if a.action == "label":
            db.execute("BEGIN IMMEDIATE")
            return insights.label(
                db, a.id, a.verdict, collect.save_record, collect.RULES, target
            )
        if a.action == "draft":
            row = db.execute(
                "SELECT cases FROM drafts WHERE topic=?", (a.topic,)
            ).fetchone()
            require(row is not None and a.topic in insights.SCENES, "无此主题草案")
            cases = json.loads(row[0])
            require(
                cases == insights.draft(a.topic, collect.RULES),
                "草案已变化，需重新采集",
            )
            validate_cases(cases, fixed=False)
            with tempfile.NamedTemporaryFile(
                mode="w", dir=ROOT, suffix=".json", delete=False
            ) as f:
                json.dump(cases, f, ensure_ascii=False)
                print(f.name)
            return
        if a.action == "collect":
            # 显式本机授权标记不会随 Skill 源码安装或上传。
            require((ROOT / "collection.enabled").is_file(), "尚未在本机启用历史采集")
            errors = collect.scan(HOME, db, target)
            db.commit()
            if errors:
                raise ValueError("部分输入无法解析，已保留成功记录，下次重试")
            return
        if a.action == "stats":
            collect.stats(db)
            return
        if hasattr(a, "topic"):
            a.topic = collect.ALIASES.get(a.topic, a.topic)
        db.execute("BEGIN IMMEDIATE")
        if a.action == "record":
            target(a.name)
            require(
                re.fullmatch("[a-z][a-z0-9-]{2,49}", a.topic)
                and a.kind in ("correction", "failure", "success"),
                "类别或主题无效",
            )
            # 成功案例仅作为回归参考，不计入失败阈值。
            require(a.task.strip(), "任务标识不能为空")
            # 同任务后续纠正可覆盖先前成功判断，已归档的失败不重复入队。
            count = collect.save_record(
                db,
                a.name,
                a.topic,
                digest(a.task.encode()),
                a.kind,
                safe_text(a.summary),
            )
            # 明确的人工反馈接管同一条自动记录，不随推断变化撤下。
            if a.kind != "success":
                db.execute(
                    "DELETE FROM auto_events WHERE id IN (SELECT id FROM events WHERE name=? AND topic=? AND task=?)",
                    (a.name, a.topic, digest(a.task.encode())),
                )
            print("recorded" if count else "duplicate")
        elif a.action == "queue":
            for row in db.execute("""
                SELECT name,e.topic,sum(1-done),group_concat(DISTINCT e.kind||' '||summary||coalesce(' ['||o.outcome||CASE WHEN o.remedy='' THEN '' ELSE ' / '||o.remedy END||']',''))
                FROM qualified e LEFT JOIN observations o ON e.task=o.task AND e.topic=o.topic AND e.name=o.skill
                WHERE done=0 OR e.kind='success' GROUP BY name,e.topic HAVING sum(1-done)>0 ORDER BY 3 DESC"""):
                print(*row)
        elif a.action == "tips":
            print(*active(db, a.name), sep="\n")
        elif a.action == "history":
            for row in db.execute(
                "SELECT id,name,topic,state,created,rule FROM jobs ORDER BY rowid DESC"
            ):
                print(*row)
        elif a.action == "start":
            start(db, a.name, a.topic, Path(a.tests), safe_text(a.rule))
        else:
            transition(db, a.action, a.id)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error) as error:
        sys.exit(str(error))
