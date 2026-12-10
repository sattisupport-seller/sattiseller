"""QA-PERF: новый access-токен для пользователя из shop.json (токен живёт access_ttl_minutes). Пишет его в shop.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.auth import issue_tokens  # noqa: E402
from app.db import SessionLocal  # noqa: E402

path = Path(sys.argv[1])
info = json.loads(path.read_text(encoding="utf-8"))
with SessionLocal() as db:
    info["access_token"] = issue_tokens(db, user_id=info["user_id"])["access_token"]
    db.commit()
path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
print("ok")
