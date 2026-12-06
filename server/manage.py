"""Cairn administration from the command line.

  python3 server/manage.py create-admin --email you@company.com --name "Your Name"
  python3 server/manage.py list-accounts
  python3 server/manage.py reset-password you@company.com
  python3 server/manage.py disable-demo
  python3 server/manage.py backup
  python3 server/manage.py list-backups
  python3 server/manage.py restore data/backups/cairn-20261203-020000-auto.db   (stop the server first)

Uses the same data folder as the server (CAIRN_DATA_DIR, default ./data). Passwords are typed at a
hidden prompt, or read from the variable named by --password-env for unattended setups.
"""
import argparse
import getpass
import os
import shutil
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from store import ROLES, Store, new_id  # noqa: E402

DATA_DIR = os.environ.get('CAIRN_DATA_DIR', os.path.join(ROOT, 'data'))
DB = os.path.join(DATA_DIR, 'cairn.db')
BACKUP_DIR = os.environ.get('CAIRN_BACKUP_DIR', os.path.join(DATA_DIR, 'backups'))
DEMO_EMAILS = ['priya@harbor.example', 'marcus@harbor.example', 'elena@harbor.example', 'tom@harbor.example',
               'grace@harbor.example', 'sam@harbor.example']


def password(args, confirm=True):
    if args.password_env:
        pw = os.environ.get(args.password_env, '')
        if not pw:
            sys.exit(f'The variable {args.password_env} is empty.')
    else:
        pw = getpass.getpass('Password (10+ characters): ')
        if confirm and getpass.getpass('Type it again: ') != pw:
            sys.exit('The passwords didn’t match. Nothing was changed.')
    if len(pw) < 10:
        sys.exit('Use at least 10 characters. Nothing was changed.')
    return pw


def server_running(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) == 0


def main():
    ap = argparse.ArgumentParser(description='Cairn administration')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('create-admin', help='create an admin sign-in (use this for your first sign-in)')
    c.add_argument('--email', required=True)
    c.add_argument('--name', required=True)
    c.add_argument('--role', default='admin', choices=ROLES)
    c.add_argument('--password-env')
    sub.add_parser('list-accounts', help='list sign-ins and roles')
    r = sub.add_parser('reset-password', help='set a new password for a sign-in')
    r.add_argument('email')
    r.add_argument('--password-env')
    sub.add_parser('disable-demo', help='turn off the six demo sign-ins')
    b = sub.add_parser('backup', help='take a backup now')
    b.add_argument('--keep', type=int, default=int(os.environ.get('CAIRN_BACKUP_KEEP', 14)))
    sub.add_parser('list-backups', help='list backups')
    rs = sub.add_parser('restore', help='replace the workspace with a backup (stop the server first)')
    rs.add_argument('file')
    rs.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8765)))
    rs.add_argument('--yes', action='store_true', help='don’t ask for confirmation')
    args = ap.parse_args()

    if args.cmd == 'restore':
        if not os.path.isfile(args.file):
            sys.exit(f'No backup at {args.file}')
        if server_running(args.port):
            sys.exit(f'Cairn is running on port {args.port}. Stop it first, then restore.')
        if not args.yes and input(f'Replace the workspace in {DB} with {args.file}? Type yes: ').strip().lower() != 'yes':
            sys.exit('Nothing was changed.')
        if os.path.exists(DB):
            Store(DB).backup(BACKUP_DIR, keep=10_000, label='before-restore', group='before-restore')
        for ext in ('-wal', '-shm'):
            if os.path.exists(DB + ext):
                os.remove(DB + ext)
        os.makedirs(DATA_DIR, exist_ok=True)
        shutil.copyfile(args.file, DB)
        print('Restored. The previous workspace was saved to', BACKUP_DIR)
        return

    store = Store(DB)
    if args.cmd == 'create-admin':
        email = args.email.strip().lower()
        if store.account_by_email(email):
            sys.exit(f'{email} already has a sign-in.')
        pw = password(args)
        uid = new_id('u')
        store.write({'users': {'upsert': [{'id': uid, 'name': args.name.strip(), 'role': 'Administrator' if args.role == 'admin' else args.role.title()}]}}, 'manage')
        store.create_account(uid, email, pw, args.role)
        store.audit('manage', 'account.create', email, args.role)
        print(f'Created {args.role} sign-in for {email}.')
    elif args.cmd == 'list-accounts':
        for a in store.accounts():
            print(f'{a["email"]:34} {a["role"]:8} {"active" if a["active"] else "disabled":9} last sign-in {a["last_login"] or "never"}')
    elif args.cmd == 'reset-password':
        a = store.account_by_email(args.email)
        if not a:
            sys.exit(f'No sign-in for {args.email}')
        store.update_account(a['id'], password=password(args))
        store.audit('manage', 'account.password_reset', a['email'])
        print(f'Password changed for {a["email"]}. Their sessions were signed out.')
    elif args.cmd == 'disable-demo':
        n = 0
        for a in store.accounts():
            if a['email'] in DEMO_EMAILS and a['active']:
                store.update_account(a['id'], active=0)
                n += 1
        store.audit('manage', 'account.disable_demo', '', f'{n} sign-ins')
        print(f'Turned off {n} demo sign-in{"s" if n != 1 else ""}.')
    elif args.cmd == 'backup':
        path = store.backup(BACKUP_DIR, keep=args.keep, label='manual', group='manual')  # manual backups rotate on their own
        store.audit('manage', 'backup.create', os.path.basename(path))
        print('Backed up to', path)
    elif args.cmd == 'list-backups':
        for b in store.backups(BACKUP_DIR):
            print(f'{b["file"]:44} {b["bytes"] / 1e6:6.1f} MB')


if __name__ == '__main__':
    main()
