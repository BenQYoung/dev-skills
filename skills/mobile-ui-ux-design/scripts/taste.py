"""按项目隔离本机 UI 偏好。只处理显式传入的规则，不读取会话或业务源码。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing
from copy import copy


def database(args):
    """以规范化的工程根路径区分同名项目，个人通用偏好使用独立文件。"""
    home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    name = 'personal'
    if args.root:
        root = Path(args.root).resolve(strict=True)
        if not root.is_dir() or not Path(args.root).is_absolute():
            raise ValueError('工程根目录必须是存在的绝对目录')
        name = hashlib.sha256(os.fsencode(root)).hexdigest()
    return home / 'mobile-ui-taste' / (name + '.sqlite3')


def read_rules(args, personal=False):
    """只读一个库；精确查询保留撤销版本，普通查询不展示已忘记的偏好。"""
    scope = copy(args)
    if personal:
        scope.root, scope.brand = None, ''
    path = database(scope)
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        if args.action == 'inspect':
            where = 'brand=? AND platform=? AND topic=?'
            values = (scope.brand, scope.platform, scope.topic)
        else:
            where = "brand IN ('', ?) AND platform IN ('', ?) AND rule IS NOT NULL"
            values = (scope.brand, scope.platform)
            if scope.topic:
                where += ' AND topic=?'
                values += (scope.topic,)
        rows = db.execute('SELECT brand, platform, topic, rule, reason, revision, updated '
                          'FROM preferences WHERE ' + where + ' ORDER BY topic, brand, platform', values)
        return [dict(row) for row in rows]


def resolve(args):
    """按主题合并两库。同级分歧交给设计者核实，禁止按保存时间默选。"""
    groups = {}
    for source in (['personal', 'project'] if args.root else ['personal']):
        for row in read_rules(args, personal=source == 'personal'):
            row['source'] = source
            groups.setdefault(row['topic'], []).append(row)

    result = {'effective': [], 'conflicts': []}
    for topic, rows in sorted(groups.items()):
        # 项目优先于个人，组合优先于单维；品牌和平台互不覆盖。
        def rank(row):
            return row['source'] == 'project', bool(row['brand']) + bool(row['platform'])
        best = max(map(rank, rows))
        winners = [row for row in rows if rank(row) == best]
        if len({row['rule'] for row in winners}) > 1:
            result['conflicts'].append({'topic': topic, 'choices': winners})
        else:
            result['effective'].append(winners[0])
    return result


def execute(db, args):
    """写操作持有事务锁，并核对原始范围与版本。"""
    scope = (args.brand, args.platform)
    db.execute('BEGIN IMMEDIATE')
    db.execute("""CREATE TABLE IF NOT EXISTS preferences (
        brand TEXT, platform TEXT, topic TEXT, rule TEXT, reason TEXT,
        revision INTEGER, updated TEXT, PRIMARY KEY (brand, platform, topic))""")
    key = (*scope, args.topic)
    old = db.execute('SELECT revision, rule, reason FROM preferences WHERE brand=? AND platform=? AND topic=?',
                     key).fetchone()
    revision = old[0] if old else 0
    # 撤销后保留版本号，避免旧会话覆盖重新创建的同名偏好。
    active = old is not None and old[1] is not None
    if args.expected != revision or (args.action == 'forget' and not active):
        raise ValueError('版本或范围不匹配，请重新查看该范围的偏好')
    # 重复确认相同内容不增加版本。未明确给出新理由时保留原有说明。
    if active and args.action == 'save' and old[1] == args.rule and args.reason in (None, old[2]):
        return {'action': 'unchanged', 'topic': args.topic, 'revision': revision}
    db.execute('INSERT OR REPLACE INTO preferences VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)',
               (*key, args.rule, args.reason, revision + 1))
    return {'action': args.action, 'topic': args.topic, 'revision': revision + 1}


def main():
    """默认只读，写入需要指定确认标志。未保存过偏好时查询不创建目录。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['show', 'resolve', 'inspect', 'save', 'forget'])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--root')
    group.add_argument('--personal', action='store_true')
    parser.add_argument('--brand', default='')
    parser.add_argument('--platform', default='')
    parser.add_argument('--topic')
    parser.add_argument('--rule')
    parser.add_argument('--reason')
    parser.add_argument('--expected', type=int, default=0)
    parser.add_argument('--confirmed', action='store_true')
    args = parser.parse_args()
    if args.personal and args.brand:
        parser.error('品牌偏好必须绑定项目')
    if any(v and v != v.strip() for v in (args.brand, args.platform, args.topic, args.rule)):
        parser.error('范围、主题和规则不能包含首尾空白')
    if args.root == '':
        parser.error('项目路径不能为空')
    if args.action == 'inspect' and not args.topic:
        parser.error('精确查询需要 --topic')
    if args.action in ('save', 'forget') and not (args.confirmed and args.topic):
        parser.error('写入和撤销需要已确认的主题及 --confirmed')
    if args.action == 'save' and not args.rule:
        parser.error('保存时需要 --rule')
    if args.action != 'save' and (args.rule is not None or args.reason is not None):
        parser.error('只有保存时允许提供规则或原因')
    if args.action == 'resolve':
        result = resolve(args)
    elif args.action in ('show', 'inspect'):
        result = read_rules(args)
    else:
        path = database(args)
        if args.action == 'forget' and not path.exists():
            parser.error('该范围没有记录')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path.as_uri() + '?mode=rwc', uri=True)) as db, db:
            result = execute(db, args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        raise SystemExit(str(error))
