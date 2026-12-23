"""Build one static, self-contained /loom/config preview from the reviewed 569 assets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
BASE = ROOT / (
    "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/"
    "2026-12-18-ep04-idea-569-stable-buttons-candidate/offline-preview"
)
FILE_PINS = {
    "index.html": "4cc70e9a639f997cf1ceb34eff0038d753a49a41bf88d506cc0a5acc1a67dcdb",
    "config.css": "2367a2cf6f1b278eb03e0d464e7a89604a85e70264e3a54272d9a4293127d039",
    "catalog.js": "a4042bda4af6cfd5099baba3bc67fc680d2969b3af092463ca3f250e947d1da8",
    "config.js": "c390fc0a38fd8c04eae91b506e013d1bf84de1a47a93641265d4987165ae7a26",
}
MAX_PAGE = 24576
ROUTE = "/loom/config"


def sha(raw):
    return sha256(raw).hexdigest()


def patch(body, old, new):
    if body.count(old) != 1:
        raise ValueError("reviewed preview structure changed")
    return body.replace(old, new, 1)


def checked(name):
    path = BASE / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular reviewed preview file")
    raw = path.read_bytes()
    if sha(raw) != FILE_PINS[name]:
        raise ValueError("569 preview differs from pin: " + name)
    return raw.decode("utf-8")


def render():
    html, css, catalog, script = (checked(name) for name in FILE_PINS)
    if "</style" in css.lower() or any("</script" in text.lower() for text in (catalog, script)):
        raise ValueError("unexpected inline markup terminator")
    html = patch(html, '    <link rel="stylesheet" href="config.css">', "    <style>\n" + css + "\n    </style>")
    html = patch(html, '    <script src="catalog.js" defer></script>\n    <script src="config.js" defer></script>\n', "")
    html = patch(html, "选择供应商、模型和思考深度。保存只更新此浏览器中的示例，不会连接 Mosaico。",
        "添加供应商、选择模型和思考深度。保存和下载只操作浏览器里的示例，不会改变 Mosaico 的设置。")
    html = patch(html, '''          <ul id="profiles" aria-label="已保存的供应商"></ul>''',
        '''          <ul id="profiles" aria-label="已保存的供应商"></ul>
          <div class="form-actions">
            <p id="export-result" role="status">只导出已保存的模型和档位，不含凭证。</p>
            <button class="edit" type="button" id="export" disabled>下载示例 JSON</button>
          </div>''')
    script = patch(script, '  const profiles = byId("profiles");',
        '''  const profiles = byId("profiles");
  const exportButton = byId("export");
  const exportResult = byId("export-result");''')
    script = patch(script, '''    byId("count").textContent = String(values.length);
    profiles.replaceChildren();''',
        '''    byId("count").textContent = String(values.length);
    exportButton.disabled = values.length === 0;
    profiles.replaceChildren();''')
    script = patch(script, '''  form.addEventListener("submit", (event) => {''',
        '''  exportButton.addEventListener("click", () => {
    const snapshot = app.snapshot(saved);
    if (!snapshot.profiles.length) return;
    const sample = { schema: 1, mode: "offline-preview", active: snapshot.active,
      profiles: snapshot.profiles.map(({provider, model, effort}) => ({provider, model, effort})) };
    const blob = new Blob([JSON.stringify(sample, null, 2) + "\\n"], {type: "application/json"});
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = "loom-model-config-example.json";
    link.hidden = true;
    document.body.append(link);
    try { link.click(); }
    finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(href), 2000);
    }
    exportResult.textContent = "已准备下载示例，未发送到设备。";
  });
  form.addEventListener("submit", (event) => {''')
    html = patch(html, "  </body>", "    <script>\n" + catalog + "\n" + script + "\n    </script>\n  </body>")
    page = html.encode("utf-8")
    if not 0 < len(page) <= MAX_PAGE:
        raise ValueError("self-contained page exceeds static resource budget")
    return page


def build(out):
    page = render()
    out.mkdir(mode=0o700)
    (out / "index.html").write_bytes(page)
    report = dict(format="loom-model-config-local-preview-1", bytes=len(page), sha256=sha(page),
                  route=ROUTE, methods=["GET", "HEAD"], stores="browser session only",
                  export="non-sensitive provider, model, and effort example", device_writes=False)
    (out / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_output", type=Path)
    a = p.parse_args()
    build(a.new_output)
