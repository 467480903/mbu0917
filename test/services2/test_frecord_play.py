"""复核 40 段回放与现场原始记录。只读取文件。"""
import hashlib
import json
from pathlib import Path

web = Path(__file__).resolve().parents[2] / "web"
report = json.loads((web / "frecord_play_data.json").read_text())
source = Path("/data/g2_traditional/frecord") / report["source"]
raw = source.read_bytes()
assert hashlib.sha256(raw).hexdigest() == report["sha256"]
lines = raw.splitlines(keepends=True)
directory = source.with_name(source.stem + "_cycles")
assert len(report["cycles"]) == len(list(directory.glob("*.csv"))) == 40
last = 1
for c in report["cycles"]:
    a, k, b = c["start_line"], c["bottom_line"], c["end_line"]
    assert last < a < k < b and min(c["drop"], c["rise"]) >= 35
    assert (directory / c["file"]).read_bytes() == c["csv"].encode() == lines[0] + b"".join(lines[a-1:b])
    last = b
print("40 段切分与网页数据逐行一致")
