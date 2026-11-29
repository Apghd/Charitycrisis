"""Compare the columns actually present in the extract with the Data Definition document.
Usage: python scripts/explore/schema_vs_definition.py <parquet_dir> <Data_Definition.docx>"""
import html, re, sys, zipfile
from pathlib import Path
import duckdb

pq, docx = Path(sys.argv[1]), sys.argv[2]
x = zipfile.ZipFile(docx).read("word/document.xml").decode("utf8")
lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", p))).strip()
         for p in re.findall(r"<w:p[ >].*?</w:p>", x, flags=re.S)]
lines = [l for l in lines if l]
doc, cur, i = {}, None, lines.index("Introduction")
while i < len(lines):
    m = re.match(r"^(Charity\w*) table data definition$", lines[i])
    if m:
        cur = m.group(1).lower().replace("charity_ar_", "charity_annual_return_"); doc[cur] = {}; i += 4; continue
    if cur and i + 2 < len(lines) and re.fullmatch(r"[a-z0-9_]+", lines[i]) and len(lines[i + 1]) < 25:
        doc[cur][lines[i]] = lines[i + 1]; i += 3; continue
    i += 1
doc["charity_other_regulators"] = doc.pop("charity_other_regulator", doc.get("charity_other_regulators", {}))
con = duckdb.connect()
for f in sorted(pq.glob("*.parquet")):
    t = f.stem
    actual = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{f}'").fetchall()]
    d = doc.get(t)
    if d is None:
        print(f"{t}: NOT IN DEFINITION DOCUMENT"); continue
    missing, extra = [c for c in d if c not in actual], [c for c in actual if c not in d]
    print(f"{t}: {len(actual)} columns; " + ("matches definition" if not missing and not extra
          else f"in doc not data: {missing}; in data not doc: {extra}"))
