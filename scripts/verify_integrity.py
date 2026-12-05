"""只读复核源文件、迁移差异、配置占位符和目标独立性；只在目标写验收记录。"""
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from sqlalchemy.engine import make_url

from app.config import PROJECT_ROOT, settings


def main():
    root = PROJECT_ROOT
    manifest = json.loads((root / "reference/source-manifest.json").read_text())
    source = Path(manifest["source_path"])
    hashes = manifest["files"]
    changed, missing = [], []
    for name, digest in hashes.items():
        path = source / name
        if not path.is_file():
            missing.append(name)
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            changed.append(name)
    extra = sorted(str(p.relative_to(source)) for p in source.rglob("*")
                   if p.is_file() and str(p.relative_to(source)) not in hashes)
    differences, identical, relocated, absent = [], [], [], []
    for name, digest in hashes.items():
        path = root / name
        if path.is_file():
            (identical if hashlib.sha256(path.read_bytes()).hexdigest() == digest else differences).append(name)
        elif name in manifest["excluded"]:
            continue
        elif name.startswith("data/") and "reports/" in name:
            reference = root / "reference/source-reports" / name
            if reference.is_file() and hashlib.sha256(reference.read_bytes()).hexdigest() == digest:
                relocated.append({"source": name, "target": str(reference.relative_to(root))})
            else:
                absent.append(name)
        else:
            absent.append(name)

    patterns = {
        "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        "provider_key": re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,})\b"),
    }
    secret_locations = []
    runtime_source_paths = []
    for path in root.rglob("*"):
        if not path.is_file() or any(part in path.parts for part in (".venv", "__pycache__", ".pytest_cache")):
            continue
        if path.stat().st_size > 3_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeError, OSError):
            continue
        name = str(path.relative_to(root))
        for number, line in enumerate(text.splitlines(), 1):
            for label, pattern in patterns.items():
                if pattern.search(line):
                    secret_locations.append({"path": name, "line": number, "category": label})
            if str(source) in line and path.suffix in (".py", ".sh", ".js", ".cjs") and path.parts[len(root.parts)] in ("app", "scripts", "mcp_servers"):
                runtime_source_paths.append({"path": name, "line": number})
    placeholders = {key: "your_" in getattr(settings, key) for key in ("chat_api_key", "embed_api_key", "rerank_api_key")}
    local_paths = [make_url(settings.database_url).database, settings.checkpointer_db_path, settings.local_index_path]
    isolated = settings.mewhelp_mode == "local" and all(Path(p).is_relative_to(root) for p in local_paths)
    counts = {}
    for filename in ("mewhelp.sqlite", "local_knowledge.sqlite"):
        path = root / "data" / filename
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            counts[filename] = {table: conn.execute('SELECT COUNT(*) FROM "' + table + '"').fetchone()[0] for table in tables}
    report = {
        "source": {"file_count": len(hashes), "changed": changed, "missing": missing, "extra": extra,
                   "unchanged": not (changed or missing or extra)},
        "target": {"identical_to_source": identical, "changed_from_source": differences,
                   "relocated_reports": relocated, "excluded": manifest["excluded"], "missing_unexpected": absent},
        "security": {"heuristic_secret_locations": secret_locations, "api_keys_are_placeholders": placeholders,
                     "note": "静态格式扫描未检出不等于完整安全审计；测试伪值和备份同样扫描，不输出匹配内容"},
        "independence": {"runtime_source_path_locations": runtime_source_paths, "local_data_inside_target": isolated},
        "data_counts": counts,
    }
    report["ok"] = report["source"]["unchanged"] and not absent and not secret_locations and all(placeholders.values()) and isolated and not runtime_source_paths
    output = root / "log/verification/integrity-final.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print("源文件：", len(hashes), "个；保持一致：", report["source"]["unchanged"])
    print("目标原样复用：", len(identical), "个；局部差异：", len(differences), "个；隔离历史报告：", len(relocated), "个")
    print("未预期缺失：", absent, "；疑似密钥位置：", secret_locations)
    print("目标本地数据隔离：", isolated, "；记录：", output)
    if not report["ok"]:
        raise RuntimeError("完整性验收未通过，请查看记录；不自动修改源或删除目标文件")


if __name__ == "__main__":
    main()
