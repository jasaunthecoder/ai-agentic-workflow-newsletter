"""Generate illustration visuals (type "image") with Nano Banana 3 on Kie.ai.

NEVER used for statistics, numbers or charts. Those are matplotlib-only (make_charts.py);
the schema rejects image prompts that ask for them.

Usage:
  python tools/generate_image.py <slug>              # show prompts + cost, then stop (no API call)
  python tools/generate_image.py <slug> --confirmed  # generate missing images (spends credits)
  python tools/generate_image.py <slug> --confirmed --only header_art [--force]

Costs credits. Run with --confirmed only after Jasaun has approved the prompts and total cost.
Model/resolution/price come from config/newsletter_style.json ("kie").
Output: <issue dir>/img/<id>.jpg (1200px wide, for email) + img/raw/<id>.png (original)
Log:    <issue dir>/image_log.json
"""
import argparse
import io
import json
import sys
import time
from datetime import datetime, timezone

import requests
from PIL import Image

from _common import ROOT, TMP, require_env
from newsletter_schema import issue_dir, load_content
from style import build_image_prompt, load_style

API = "https://api.kie.ai/api/v1/jobs"
UPLOAD = "https://kieai.redpandaai.co/api/file-stream-upload"  # upload host differs from API host (see workflow)
MASCOT_CACHE = TMP / "kie_mascot_url.json"
UPLOAD_TTL_S = 20 * 3600  # Kie deletes uploads after 24 h; refresh with margin
POLL_EVERY_S, POLL_TIMEOUT_S = 5, 300


class KieError(RuntimeError):
    pass


def kie_check(resp: requests.Response, what: str) -> dict:
    """Kie returns HTTP 200 with an error code in the body; normalise both."""
    try:
        body = resp.json()
    except ValueError:
        raise KieError(f"{what}: HTTP {resp.status_code}, non-JSON response: {resp.text[:200]}")
    code = body.get("code", resp.status_code)
    if resp.status_code != 200 or code != 200:
        hint = {401: "check KIE_API_KEY in .env", 402: "insufficient Kie.ai credits; top up at kie.ai",
                429: "rate limited; wait and retry"}.get(code, "")
        raise KieError(f"{what}: code {code}: {body.get('msg')} {('(' + hint + ')') if hint else ''}")
    return body


def mascot_url(key: str) -> str:
    if MASCOT_CACHE.exists():
        cache = json.loads(MASCOT_CACHE.read_text())
        if time.time() - cache.get("uploaded_at", 0) < UPLOAD_TTL_S:
            return cache["url"]
    path = ROOT / load_style()["logos"]["mascot_ref"]
    with open(path, "rb") as f:
        resp = requests.post(UPLOAD, headers={"Authorization": f"Bearer {key}"},
                             files={"file": (path.name, f, "image/png")},
                             data={"uploadPath": "goat-mode/brand", "fileName": path.name}, timeout=60)
    body = kie_check(resp, "mascot upload")
    url = body["data"]["downloadUrl"]
    MASCOT_CACHE.write_text(json.dumps({"url": url, "uploaded_at": time.time()}))
    print(f"  uploaded mascot reference -> {url}")
    return url


def create_task(key: str, prompt: str, aspect: str, refs: list[str]) -> str:
    kie = load_style()["kie"]
    payload = {"model": kie["model"], "input": {
        "prompt": prompt, "image_input": refs, "aspect_ratio": aspect,
        "resolution": kie["resolution"], "output_format": kie["output_format"]}}
    resp = requests.post(f"{API}/createTask", json=payload,
                         headers={"Authorization": f"Bearer {key}"}, timeout=60)
    return kie_check(resp, "createTask")["data"]["taskId"]


def wait_for(key: str, task_id: str) -> dict:
    deadline = time.time() + POLL_TIMEOUT_S
    while time.time() < deadline:
        resp = requests.get(f"{API}/recordInfo", params={"taskId": task_id},
                            headers={"Authorization": f"Bearer {key}"}, timeout=30)
        data = kie_check(resp, "recordInfo")["data"]
        state = data.get("state")
        if state == "success":
            return data
        if state == "fail":
            raise KieError(f"task {task_id} failed: {data.get('failCode')} {data.get('failMsg')}")
        time.sleep(POLL_EVERY_S)
    raise KieError(f"task {task_id} timed out after {POLL_TIMEOUT_S}s (it may still finish; check recordInfo)")


def save_image(url: str, img_dir, vid: str, width: int):
    raw = requests.get(url, timeout=120)
    raw.raise_for_status()
    (img_dir / "raw").mkdir(exist_ok=True)
    (img_dir / "raw" / f"{vid}.png").write_bytes(raw.content)
    im = Image.open(io.BytesIO(raw.content)).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    out = img_dir / f"{vid}.jpg"
    im.save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--confirmed", action="store_true", help="actually call Kie.ai and spend credits")
    ap.add_argument("--only", help="generate just this visual id")
    ap.add_argument("--force", action="store_true", help="regenerate even if the image exists")
    args = ap.parse_args()

    c = load_content(args.slug)
    style = load_style()
    kie, ratios = style["kie"], style["image_style"]["aspect_ratios"]
    idir = issue_dir(args.slug)
    img_dir = idir / "img"
    img_dir.mkdir(parents=True, exist_ok=True)

    images = c.images()
    if args.only:
        images = [v for v in images if v.id == args.only]
        if not images:
            raise SystemExit(f"No image visual with id '{args.only}'")
    todo = [v for v in images if args.force or not (img_dir / f"{v.id}.jpg").exists()]
    skipped = [v.id for v in images if v not in todo]

    price = kie["cost_per_image_usd"][kie["resolution"]]
    print(f"Model {kie['model']} @ {kie['resolution']} (${price:.3f}/image)")
    for v in todo:
        print(f"\n[{v.id}] role={v.role} aspect={ratios[v.role]} mascot={'yes' if v.use_mascot else 'no'}")
        print(f"  scene: {v.prompt}")
    if skipped:
        print(f"\nAlready generated, skipping: {', '.join(skipped)} (use --force to redo)")
    print(f"\nTOTAL: {len(todo)} image(s) x ${price:.3f} = ${len(todo) * price:.2f}")
    if not todo:
        return
    if not args.confirmed:
        print("Not generating: re-run with --confirmed once the prompts and cost are approved.")
        return

    key = require_env("KIE_API_KEY")
    log_path = idir / "image_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    failures = 0
    ref_url = None
    for v in todo:
        prompt = build_image_prompt(v.prompt, v.use_mascot)
        entry = {"id": v.id, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "model": kie["model"], "resolution": kie["resolution"], "prompt": prompt}
        try:
            refs = []
            if v.use_mascot:
                ref_url = ref_url or mascot_url(key)
                refs = [ref_url]
            print(f"\n[{v.id}] creating task...")
            task_id = create_task(key, prompt, ratios[v.role], refs)
            entry["task_id"] = task_id
            data = wait_for(key, task_id)
            url = json.loads(data["resultJson"])["resultUrls"][0]
            out = save_image(url, img_dir, v.id, style["email"]["image_width_px"])
            entry.update(status="success", result_url=url, credits=data.get("creditsConsumed"), file=str(out))
            print(f"[{v.id}] done -> {out} (credits: {data.get('creditsConsumed')})")
        except (KieError, requests.RequestException, KeyError, ValueError) as e:
            failures += 1
            entry.update(status="error", error=str(e))
            print(f"[{v.id}] ERROR: {e}")
        log.append(entry)
        log_path.write_text(json.dumps(log, indent=2))
    print(f"\nLogged to {log_path}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
