"""Package the static Next export and frontend notices into the Python wheel."""

import shutil
from pathlib import Path

base = Path(__file__).resolve().parents[1]
web = base / "web"
target = base / "modelswitch/ui"
if not (web / "out/index.html").is_file():
    raise SystemExit("Run npm run build in web/ first")
if target.exists():
    shutil.rmtree(target)
shutil.copytree(web / "out", target)
notices = []
for name in ["react", "react-dom", "scheduler", "lucide-react", "next", "styled-jsx"]:
    path = (
        web
        / "node_modules"
        / name
        / ("license.md" if name in {"next", "styled-jsx"} else "LICENSE")
    )
    notices.append(name + "\n" + path.read_text(encoding="utf-8"))
(target / "THIRD_PARTY.txt").write_text("\n\n".join(notices), encoding="utf8")
