"""Ellenőrzi a google_client.json-t a program saját szabályával (a tartalmát nem írja ki).

Használat (a tároló gyökeréből): python packaging/check_client.py <google_client.json>
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import postit_server as p  # noqa: E402

with open(sys.argv[1], encoding="utf-8") as f:
    creds, err = p.Syncer.check_client(json.load(f))
sys.exit(0 if creds else "GOOGLE_CLIENT_JSON hibás: " + err)
