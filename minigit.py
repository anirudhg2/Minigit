#!/usr/bin/env python3
"""MiniGit - a minimal version-control system inspired by Git.

Objects (blobs, trees, commits) are stored content-addressed by their
SHA-1 hash and zlib-compressed under .minigit/objects, like Git.

Usage:
  python minigit.py init
  python minigit.py add <file> [<file> ...]
  python minigit.py commit -m "message"
  python minigit.py status
  python minigit.py log
  python minigit.py diff <file>
  python minigit.py branch [<name>]
  python minigit.py checkout <branch-or-commit>
"""
import argparse
import difflib
import hashlib
import json
import os
import sys
import time
import zlib

REPO_DIR = ".minigit"


# ---------------------------------------------------------------- paths
def repo_path(*parts):
    return os.path.join(REPO_DIR, *parts)


def require_repo():
    if not os.path.isdir(REPO_DIR):
        sys.exit("fatal: not a minigit repository (run 'minigit init')")


# ---------------------------------------------------------------- objects
def hash_object(data: bytes, obj_type: str, write: bool = True) -> str:
    """Store data as an object; return its SHA-1 id."""
    full = f"{obj_type} {len(data)}".encode() + b"\x00" + data
    oid = hashlib.sha1(full).hexdigest()
    if write:
        path = repo_path("objects", oid[:2], oid[2:])
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(zlib.compress(full))
    return oid


def read_object(oid: str):
    """Return (type, data) for an object id."""
    path = repo_path("objects", oid[:2], oid[2:])
    if not os.path.exists(path):
        sys.exit(f"fatal: object {oid} not found")
    with open(path, "rb") as f:
        full = zlib.decompress(f.read())
    header, data = full.split(b"\x00", 1)
    obj_type, size = header.decode().split()
    assert int(size) == len(data), "corrupt object"
    return obj_type, data


# ---------------------------------------------------------------- index (staging area)
def read_index() -> dict:
    path = repo_path("index")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def write_index(index: dict):
    with open(repo_path("index"), "w") as f:
        json.dump(index, f, indent=2, sort_keys=True)


# ---------------------------------------------------------------- refs
def read_head():
    """Return (branch_name or None, commit_id or None)."""
    with open(repo_path("HEAD")) as f:
        head = f.read().strip()
    if head.startswith("ref: "):
        ref = head[5:]
        branch = ref.split("/")[-1]
        ref_path = repo_path(ref)
        if os.path.exists(ref_path):
            with open(ref_path) as f:
                return branch, f.read().strip()
        return branch, None
    return None, head  # detached HEAD


def update_head(commit_id: str):
    branch, _ = read_head()
    if branch:
        with open(repo_path("refs", "heads", branch), "w") as f:
            f.write(commit_id + "\n")
    else:
        with open(repo_path("HEAD"), "w") as f:
            f.write(commit_id + "\n")


def resolve(name: str) -> str:
    """Resolve a branch name or (abbreviated) commit id to a full id."""
    branch_path = repo_path("refs", "heads", name)
    if os.path.exists(branch_path):
        with open(branch_path) as f:
            return f.read().strip()
    if len(name) >= 4:
        obj_dir = repo_path("objects", name[:2])
        if os.path.isdir(obj_dir):
            matches = [name[:2] + n for n in os.listdir(obj_dir) if n.startswith(name[2:])]
            if len(matches) == 1:
                return matches[0]
    sys.exit(f"fatal: unknown revision '{name}'")


# ---------------------------------------------------------------- trees & commits
def build_tree(index: dict) -> str:
    entries = [{"path": p, "oid": oid} for p, oid in sorted(index.items())]
    return hash_object(json.dumps(entries).encode(), "tree")


def read_tree(tree_id: str) -> dict:
    _, data = read_object(tree_id)
    return {e["path"]: e["oid"] for e in json.loads(data)}


def read_commit(commit_id: str) -> dict:
    obj_type, data = read_object(commit_id)
    if obj_type != "commit":
        sys.exit(f"fatal: {commit_id} is not a commit")
    return json.loads(data)


def tracked_files_at(commit_id):
    return read_tree(read_commit(commit_id)["tree"]) if commit_id else {}


def working_files():
    files = []
    for root, dirs, names in os.walk("."):
        dirs[:] = [d for d in dirs if d not in (REPO_DIR, ".git", "__pycache__")]
        for n in names:
            files.append(os.path.relpath(os.path.join(root, n), ".").replace(os.sep, "/"))
    return sorted(files)


def file_oid(path: str) -> str:
    with open(path, "rb") as f:
        return hash_object(f.read(), "blob", write=False)


# ---------------------------------------------------------------- commands
def cmd_init(_):
    if os.path.isdir(REPO_DIR):
        sys.exit("minigit repository already exists")
    os.makedirs(repo_path("objects"))
    os.makedirs(repo_path("refs", "heads"))
    with open(repo_path("HEAD"), "w") as f:
        f.write("ref: refs/heads/main\n")
    write_index({})
    print(f"Initialized empty MiniGit repository in {os.path.abspath(REPO_DIR)}")


def cmd_add(args):
    require_repo()
    index = read_index()
    for path in args.files:
        path = os.path.relpath(path).replace(os.sep, "/")
        if os.path.exists(path):
            with open(path, "rb") as f:
                index[path] = hash_object(f.read(), "blob")
        elif path in index:
            del index[path]  # stage a deletion
        else:
            sys.exit(f"fatal: pathspec '{path}' did not match any files")
    write_index(index)


def cmd_commit(args):
    require_repo()
    index = read_index()
    branch, parent = read_head()
    if parent and read_tree(read_commit(parent)["tree"]) == index:
        sys.exit("nothing to commit, working tree clean")
    commit = {
        "tree": build_tree(index),
        "parent": parent,
        "author": os.environ.get("MINIGIT_AUTHOR", os.environ.get("USER", "unknown")),
        "timestamp": int(time.time()),
        "message": args.message,
    }
    oid = hash_object(json.dumps(commit, sort_keys=True).encode(), "commit")
    update_head(oid)
    print(f"[{branch or 'detached'} {oid[:7]}] {args.message}")


def cmd_log(_):
    require_repo()
    _, oid = read_head()
    while oid:
        c = read_commit(oid)
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(c["timestamp"]))
        print(f"commit {oid}\nAuthor: {c['author']}\nDate:   {when}\n\n    {c['message']}\n")
        oid = c["parent"]


def cmd_status(_):
    require_repo()
    branch, head = read_head()
    print(f"On branch {branch}" if branch else f"HEAD detached at {head[:7]}")
    committed, index = tracked_files_at(head), read_index()

    staged = [("new file" if p not in committed else "modified", p)
              for p in index if committed.get(p) != index[p]]
    staged += [("deleted", p) for p in committed if p not in index]
    unstaged, untracked = [], []
    for p in working_files():
        if p in index:
            if file_oid(p) != index[p]:
                unstaged.append(("modified", p))
        else:
            untracked.append(p)
    unstaged += [("deleted", p) for p in index if not os.path.exists(p)]

    for title, items in (("Changes to be committed:", staged),
                         ("Changes not staged for commit:", unstaged)):
        if items:
            print(f"\n{title}")
            for kind, p in sorted(items, key=lambda x: x[1]):
                print(f"    {kind}:   {p}")
    if untracked:
        print("\nUntracked files:")
        for p in untracked:
            print(f"    {p}")
    if not (staged or unstaged or untracked):
        print("nothing to commit, working tree clean")


def cmd_diff(args):
    require_repo()
    path = args.file
    index = read_index()
    old = read_object(index[path])[1].decode(errors="replace").splitlines(keepends=True) if path in index else []
    new = open(path, errors="replace").read().splitlines(keepends=True) if os.path.exists(path) else []
    sys.stdout.writelines(difflib.unified_diff(old, new, f"a/{path}", f"b/{path}"))


def cmd_branch(args):
    require_repo()
    current, head = read_head()
    if args.name:
        if not head:
            sys.exit("fatal: cannot create a branch before the first commit")
        with open(repo_path("refs", "heads", args.name), "w") as f:
            f.write(head + "\n")
        print(f"Created branch '{args.name}'")
    else:
        for b in sorted(os.listdir(repo_path("refs", "heads"))):
            print(("* " if b == current else "  ") + b)


def cmd_checkout(args):
    require_repo()
    _, head = read_head()
    target = resolve(args.target)
    old_files, new_files = tracked_files_at(head), tracked_files_at(target)

    # refuse to overwrite uncommitted work
    for p, oid in old_files.items():
        if os.path.exists(p) and file_oid(p) != oid:
            sys.exit(f"error: uncommitted changes in '{p}'; commit them first")

    for p in old_files:
        if p not in new_files and os.path.exists(p):
            os.remove(p)
    for p, oid in new_files.items():
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "wb") as f:
            f.write(read_object(oid)[1])
    write_index(new_files)

    with open(repo_path("HEAD"), "w") as f:
        if os.path.exists(repo_path("refs", "heads", args.target)):
            f.write(f"ref: refs/heads/{args.target}\n")
            print(f"Switched to branch '{args.target}'")
        else:
            f.write(target + "\n")
            print(f"HEAD is now at {target[:7]}")


# ---------------------------------------------------------------- CLI
def main():
    parser = argparse.ArgumentParser(prog="minigit", description="A minimal Git-like version control system")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init").set_defaults(func=cmd_init)
    p = sub.add_parser("add"); p.add_argument("files", nargs="+"); p.set_defaults(func=cmd_add)
    p = sub.add_parser("commit"); p.add_argument("-m", "--message", required=True); p.set_defaults(func=cmd_commit)
    sub.add_parser("log").set_defaults(func=cmd_log)
    sub.add_parser("status").set_defaults(func=cmd_status)
    p = sub.add_parser("diff"); p.add_argument("file"); p.set_defaults(func=cmd_diff)
    p = sub.add_parser("branch"); p.add_argument("name", nargs="?"); p.set_defaults(func=cmd_branch)
    p = sub.add_parser("checkout"); p.add_argument("target"); p.set_defaults(func=cmd_checkout)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
