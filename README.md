# MiniGit

A minimal version-control system written from scratch in Python, modelled on how Git works internally.

## Features
- **Content-addressable storage**: files (blobs), directory snapshots (trees) and commits are stored as zlib-compressed objects named by their SHA-1 hash, the same idea Git uses.
- **Staging area**: `add` stages changes in an index; `commit` snapshots the index.
- **History**: commits link to their parent, so `log` walks the full history.
- **Branching**: create branches and switch between them with `checkout`. Checkout refuses to overwrite uncommitted work.
- **Status and diff**: shows staged, unstaged and untracked files, plus line-by-line diffs.

## Usage
```bash
python minigit.py init
python minigit.py add notes.txt src/app.py
python minigit.py commit -m "first commit"
python minigit.py status
python minigit.py diff notes.txt
python minigit.py log
python minigit.py branch feature
python minigit.py checkout feature
```

## How it works
```
.minigit/
├── HEAD              # "ref: refs/heads/main" or a commit id (detached)
├── index             # staging area: path -> blob id
├── refs/heads/       # one file per branch, holding its latest commit id
└── objects/ab/cdef…  # compressed blobs, trees and commits, keyed by SHA-1
```
Each object is stored as `"<type> <size>\0<content>"`, hashed with SHA-1 and compressed with zlib.
A commit holds its tree id, its parent commit id, the author, a timestamp and the message.

## Requirements
Python 3.8+ with no external libraries.
