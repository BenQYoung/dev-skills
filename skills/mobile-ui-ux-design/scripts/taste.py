"""按项目隔离本机 UI 偏好。只处理显式传入的规则，不读取会话或业务源码。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing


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


def execute(db, args):
    """查询只返回匹配范围。修改和撤销必须同时匹配范围、键和版本。"""
    scope = (args.brand, args.platform)
    if args.action == 'show':
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT brand, platform, topic, rule, reason, revision, updated
            FROM preferences WHERE brand IN ('', ?) AND platform IN ('', ?)
            AND rule IS NOT NULL ORDER BY topic, brand, platform
        """, scope)
        return [dict(row) for row in rows]

    db.execute('BEGIN IMMEDIATE')
    db.execute("""CREATE TABLE IF NOT EXISTS preferences (
        brand TEXT, platform TEXT, topic TEXT, rule TEXT, reason TEXT,
        revision INTEGER, updated TEXT, PRIMARY KEY (brand, platform, topic))""")
    key = (*scope, args.topic)
    old = db.execute('SELECT revision, rule FROM preferences WHERE brand=? AND platform=? AND topic=?',
                     key).fetchone()
    revision = old[0] if old else 0
    # 撤销后保留版本号，避免旧会话覆盖重新创建的同名偏好。
    active = old is not None and old[1] is not None
    if args.expected != (revision if active else 0) or (args.action == 'forget' and not active):
        raise ValueError('版本或范围不匹配，请重新查看该范围的偏好')
    db.execute('INSERT OR REPLACE INTO preferences VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)',
               (*key, args.rule, args.reason, revision + 1))
    return {'action': args.action, 'topic': args.topic, 'revision': revision + 1}


def main():
    """默认只读，写入需要指定确认标志。未保存过偏好时查询不创建目录。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['show', 'save', 'forget'])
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
    if args.action != 'show' and not (args.confirmed and args.topic):
        parser.error('写入和撤销需要已确认的主题及 --confirmed')
    if args.action == 'save' and not args.rule:
        parser.error('保存时需要 --rule')
    if args.action != 'save' and (args.rule is not None or args.reason is not None):
        parser.error('只有保存时允许提供规则或原因')
    path = database(args)
    if args.action == 'show':
        if not path.exists():
            print('[]')
            return
        mode = 'ro'
    else:
        if args.action == 'forget' and not path.exists():
            parser.error('该范围没有记录')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        mode = 'rwc'
    with closing(sqlite3.connect(path.as_uri() + '?mode=' + mode, uri=True)) as db, db:
        result = execute(db, args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        raise SystemExit(str(error))
